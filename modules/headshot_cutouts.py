"""
headshot_cutouts.py -- PC1 (claude/HANDOFF_PC1_PLAYER_CARD_2026-12-02.md s.2):
cut-out headshots for the player card's hero band.

    assets/headshots/cutouts/<player-slug>.webp    one per library photo
    assets/headshots/cutouts/rejected.json         {"rejected": [slugs]}

Both live inside the headshot library's folder, so they are private state
like the photos themselves (config/STATE_MANIFEST.json's dir assets/headshots
covers everything below it): state.py push carries them, and the public repo
never holds a player photo. headshots.library() skips the cutouts folder.

MAKING THEM (Nick's desk, scripts/headshot_cutouts.py): rembg (MODEL below,
BiRefNet general lite since 12-02) gives each library photo a soft mask; this
module tidies it -- keep the largest region, fill its holes, feather the edge
(tidy_mask, tested on drawn figures) -- and writes the photo with that alpha
as WebP (cut-outs measured smaller as WebP than PNG, and the library is
already WebP, which every browser the hub serves shows). rembg is imported
only inside rembg_remover(): nothing else in the engine needs it, and the
cloud runs never make a cut-out, they only read them.

IDEMPOTENT: a cut-out newer than its photo is skipped; --force redoes all.
A replaced photo (headshots.py add --replace) is newer than its cut-out, so
the next run redoes it.

USING THEM (choose): the card shows the cut-out when one exists and its slug
is not rejected; otherwise the original, framed (a rounded box with a ring in
the band's colour, never the bare grey box); no photo: the framed initials.
"""

from __future__ import annotations

import base64
import io
import json
from collections import deque
from pathlib import Path
from typing import Callable, Dict, Optional

from . import headshots as hs

CUT_DIRNAME = hs.CUT_DIRNAME        # one name: headshots.library skips it
REJECT_FILE = "rejected.json"
EXT = ".webp"
QUALITY = 82
ALPHA_QUALITY = 90
MODEL = "birefnet-general-lite"   # rembg's model: Nick's pick on the compare sheet, 12-02 (column E)
THRESH = 96                       # the soft mask's cut: >= is the figure
ERODE = 1                         # px pulled in from the edge before the feather (drops a grey fringe)
FEATHER = 1.2                     # px, the edge's blur (a 1-2 px feather)

# 12-02 (Nick: "guys are missing shoulders a lot of the time", about 1 in 3):
# `compare` cuts a few named players each of these ways, side by side, so he
# can pick one; the winner becomes MODEL / THRESH / ERODE above. Nick: "B is
# still missing some shoulders. GO with D or E" -- E, the lighter of the two
# (D ran out of memory once on his desk).
COMPARE = (
    ("A: now", "isnet-general-use", 128, 0),
    ("B: looser cut", "isnet-general-use", 64, 1),
    ("C: people model", "u2net_human_seg", 96, 1),
    ("D: portrait model", "birefnet-portrait", 96, 1),
    ("E: general HD model, lite", "birefnet-general-lite", 96, 1),
)


class CutoutError(hs.HeadshotError):
    pass


def cut_dir(base_path=".") -> Path:
    return hs.lib_dir(base_path) / CUT_DIRNAME


def cut_path(base_path, slug: str) -> Path:
    return cut_dir(base_path) / f"{slug}{EXT}"


def rejected(base_path=".") -> set:
    """The slugs whose cut-out looks wrong (Nick's list): they show framed.
    No file: none. A file that isn't {"rejected": [slugs]} RAISES."""
    p = cut_dir(base_path) / REJECT_FILE
    if not p.is_file():
        return set()
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise CutoutError(f"{p} is not valid JSON ({e})") from None
    lst = obj.get("rejected") if isinstance(obj, dict) else None
    if not isinstance(lst, list) or not all(isinstance(x, str) and hs.SLUG_FILE.match(x + EXT) for x in lst):
        raise CutoutError(f"{p} must be {{\"rejected\": [player slugs]}}")
    return set(lst)


def set_rejected(base_path, slug: str, on: bool) -> bool:
    """Add (on) or remove a slug; True when the list changed."""
    cur = rejected(base_path)
    new = (cur | {slug}) if on else (cur - {slug})
    if new == cur:
        return False
    p = cut_dir(base_path) / REJECT_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    obj = {"_comment": "Players whose cut-out headshot looks wrong: the card shows their photo framed instead "
                       "(python scripts\\headshot_cutouts.py reject|allow \"<Player Name>\").",
           "rejected": sorted(new)}
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(p)
    return True


def choose(base_path, photos: Dict[str, str]) -> Dict[str, dict]:
    """{card key: {"path": the file to serve, relative to base, "kind": "cut"
    | "framed"}} for hub_cards' {key: library photo path}. A cut-out serves
    when it exists and isn't rejected; else the original, framed."""
    base = Path(base_path)
    rej = rejected(base)
    out = {}
    for k, rel in photos.items():
        slug = Path(rel).stem
        c = cut_path(base, slug)
        if slug not in rej and c.is_file():
            out[k] = {"path": c.relative_to(base).as_posix(), "kind": "cut"}
        else:
            out[k] = {"path": rel, "kind": "framed"}
    return out


# =============================================================================
# the mask's tidy-up (tested on drawn figures; numpy + Pillow only)
# =============================================================================

def _components(binary) -> tuple:
    """(labels, sizes): 4-connected regions of a boolean array, labels from 1."""
    import numpy as np
    h, w = binary.shape
    lab = np.zeros((h, w), dtype=np.int32)
    flat = binary.ravel()
    lf = lab.ravel()
    sizes = [0]
    n = 0
    for start in np.flatnonzero(flat):
        if lf[start]:
            continue
        n += 1
        lf[start] = n
        q = deque([int(start)])
        cnt = 0
        while q:
            i = q.popleft()
            cnt += 1
            r, c = divmod(i, w)
            for j, ok in ((i - w, r > 0), (i + w, r < h - 1), (i - 1, c > 0), (i + 1, c < w - 1)):
                if ok and flat[j] and not lf[j]:
                    lf[j] = n
                    q.append(j)
        sizes.append(cnt)
    return lab, sizes


def tidy_mask(mask, thresh: int = THRESH, feather: float = FEATHER, erode: int = ERODE):
    """A soft mask (uint8 0-255, H x W) -> the cut-out's alpha (uint8): the
    largest figure region only (stray specks dropped), its holes filled (a
    background region that doesn't reach the border), the edge feathered by
    a Gaussian blur of `feather` px, after pulling the edge in by `erode` px
    (drops the photo's grey fringe). An empty mask RAISES (no figure)."""
    import numpy as np
    from PIL import Image, ImageFilter
    m = np.asarray(mask)
    if m.ndim != 2:
        raise CutoutError(f"the mask must be one channel, not {m.shape}")
    fg = m >= thresh
    lab, sizes = _components(fg)
    if len(sizes) < 2:
        raise CutoutError("the mask holds no figure")
    keep = int(np.argmax(sizes[1:])) + 1
    fg = lab == keep
    bg_lab, _bs = _components(~fg)
    edge = set(np.unique(np.concatenate([bg_lab[0], bg_lab[-1], bg_lab[:, 0], bg_lab[:, -1]])).tolist()) - {0}
    holes = (bg_lab > 0) & ~np.isin(bg_lab, list(edge))
    fg = fg | holes
    im = Image.fromarray((fg * 255).astype("uint8"), "L")
    for _ in range(max(0, int(erode))):
        im = im.filter(ImageFilter.MinFilter(3))
    if feather > 0:
        im = im.filter(ImageFilter.GaussianBlur(feather))
    return np.asarray(im, dtype="uint8")


def compose(photo, alpha):
    """The photo (Pillow image) with `alpha` as its alpha channel (RGBA)."""
    from PIL import Image
    rgb = photo.convert("RGB")
    a = Image.fromarray(alpha, "L")
    if a.size != rgb.size:
        raise CutoutError(f"the mask is {a.size}, the photo {rgb.size}")
    out = rgb.copy()
    out.putalpha(a)
    return out


def encode(img, fmt: str = "webp") -> bytes:
    buf = io.BytesIO()
    if fmt == "webp":
        img.save(buf, "WEBP", quality=QUALITY, alpha_quality=ALPHA_QUALITY, method=6)
    elif fmt == "png":
        img.save(buf, "PNG", optimize=True)
    else:
        raise CutoutError(f"unknown format {fmt}")
    return buf.getvalue()


# =============================================================================
# making them (Nick's desk)
# =============================================================================

def rembg_remover(model: str = MODEL) -> Callable:
    """rembg's soft mask for a Pillow image, as a uint8 array. RAISES with a
    plain message when rembg isn't installed."""
    try:
        import rembg                                          # noqa: F401 -- Nick's desk only
    except ImportError:
        raise CutoutError("rembg is not installed, and making cut-outs needs it: run  python -m pip install \"rembg[cpu]\"  "
                          "once (the first run then downloads its model) and try again") from None
    import numpy as np
    session = rembg.new_session(model)

    def remove(img):
        m = rembg.remove(img, session=session, only_mask=True)
        return np.asarray(m.convert("L") if hasattr(m, "convert") else m, dtype="uint8")
    return remove


def make_one(base_path, slug: str, src: Path, remover: Callable, *, force: bool = False,
             thresh: int = THRESH, erode: int = ERODE) -> str:
    """One cut-out: "made", "skipped" (newer than its photo) or raises."""
    from PIL import Image
    out = cut_path(base_path, slug)
    if not force and out.is_file() and out.stat().st_mtime >= Path(src).stat().st_mtime:
        return "skipped"
    im = Image.open(src)
    im.load()
    alpha = tidy_mask(remover(im.convert("RGB")), thresh=thresh, erode=erode)
    data = encode(compose(im, alpha))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(out)
    return "made"


def make_all(base_path, remover: Callable = None, *, force: bool = False, only=None,
             thresh: int = THRESH, erode: int = ERODE) -> list:
    """make_one for every library photo (or the slugs in `only`): [{"slug",
    "status": made / skipped / failed, "detail", "bytes"}]. The remover is
    rembg's unless given (tests pass a stand-in)."""
    lib = hs.library(base_path)
    if remover is None:
        remover = rembg_remover()
    rows = []
    for slug, src in sorted(lib.items()):
        if only is not None and slug not in only:
            continue
        try:
            st = make_one(base_path, slug, src, remover, force=force, thresh=thresh, erode=erode)
            rows.append({"slug": slug, "status": st, "detail": "", "bytes": cut_path(base_path, slug).stat().st_size})
        except Exception as e:                                # noqa: BLE001 -- one bad photo, named
            rows.append({"slug": slug, "status": "failed", "detail": f"{type(e).__name__}: {e}", "bytes": 0})
    return rows


def after_add(base_path, slug: str) -> str:
    """The headshots step's hook (scripts/headshots.py add / add-folder): the
    new photo's cut-out when rembg is installed, a line saying what happened."""
    try:
        remover = rembg_remover()
    except CutoutError:
        return "no cut-out yet (rembg isn't installed; the card frames the photo until " \
               "python scripts\\headshot_cutouts.py runs)"
    try:
        st = make_one(base_path, slug, hs.library(base_path)[slug], remover, force=True)
        return f"cut-out {st}"
    except Exception as e:                                    # noqa: BLE001
        return f"no cut-out ({type(e).__name__}: {e}); the card frames the photo"


SHEET_BANDS = ("team-blue", "team-orange", "team-teal", "team-plum", "seq-3")


def contact_sheet(base_path, out_html: Path) -> int:
    """Every cut-out on each band colour (the tokens'), for one look-over;
    rejected ones marked. Writes out_html (scratch: _to_delete\\cutouts\\);
    returns how many."""
    from .hub_v2 import tokens
    v = tokens.values()
    rej = rejected(base_path)
    lib = hs.library(base_path)
    cells = []
    for slug in sorted(lib):
        c = cut_path(base_path, slug)
        if not c.is_file():
            continue
        uri = "data:image/webp;base64," + base64.b64encode(c.read_bytes()).decode("ascii")
        bands = "".join(f'<div class="b" style="background:{v[t]}"><img src="{uri}" alt=""></div>' for t in SHEET_BANDS)
        cells.append(f'<figure{" class=r" if slug in rej else ""}><figcaption>{slug}'
                     f'{" (rejected)" if slug in rej else ""}</figcaption><div class="row">{bands}</div></figure>')
    css = ("body{font:14px system-ui;margin:16px;background:#f3f4f6}figure{margin:0 0 14px}"
           "figure.r figcaption{color:#b91c1c}.row{display:flex;gap:6px}.b{width:120px;height:120px;"
           "display:flex;align-items:flex-end;justify-content:center;border-radius:10px;overflow:hidden}"
           ".b img{width:100%;height:100%;object-fit:contain;object-position:center bottom}")
    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(f"<!doctype html><meta charset=utf-8><title>Cut-outs</title><style>{css}</style>"
                        f"<h1>Cut-outs: {len(cells)}</h1><p>A wrong one: python scripts\\headshot_cutouts.py "
                        "reject \"Player Name\"</p>" + "".join(cells), encoding="utf-8")
    return len(cells)


def compare_sheet(base_path, slugs, out_html: Path, settings=COMPARE, remover_for: Callable = None,
                  echo=None) -> int:
    """12-02: each named player cut each of `settings`' ways ((label, model,
    thresh, erode)), side by side on a team colour and the grey, written to
    out_html (scratch) only -- nothing in the library changes. remover_for:
    model -> remover (rembg_remover unless given). ONE MODEL IN MEMORY AT A
    TIME (the HD ones need about 1 GB each; two at once ran Nick's desk out of
    memory): each model's columns are cut for every player, then it is let go.
    A model that won't load or run shows its error in its cells; the others
    go on. Returns how many players."""
    import gc
    from PIL import Image
    from .hub_v2 import tokens
    v = tokens.values()
    lib = hs.library(base_path)
    remover_for = remover_for or rembg_remover
    photos = {}
    for slug in slugs:
        im = Image.open(lib[slug])
        im.load()
        photos[slug] = im
    cells = {}                                                # (slug, i) -> html
    for model in dict.fromkeys(m for _l, m, _t, _e in settings):
        cols = [(i, t, e) for i, (_l, m, t, e) in enumerate(settings) if m == model]
        try:
            rm = remover_for(model)
        except Exception as e:                                # noqa: BLE001 -- shown in its cells
            for slug in slugs:
                for i, _t, _e in cols:
                    cells[(slug, i)] = f'<div class="x">{model} would not load: {type(e).__name__}</div>'
            if echo:
                echo(f"  {model}: would not load ({type(e).__name__}); its column says so")
            continue
        for slug in slugs:
            try:
                mask = rm(photos[slug].convert("RGB"))
            except Exception as e:                            # noqa: BLE001
                for i, _t, _e in cols:
                    cells[(slug, i)] = f'<div class="x">{model} failed: {type(e).__name__}</div>'
                continue
            for i, t, e in cols:
                img = compose(photos[slug], tidy_mask(mask, thresh=t, erode=e))
                uri = "data:image/webp;base64," + base64.b64encode(encode(img)).decode("ascii")
                cells[(slug, i)] = "".join(f'<div class="b" style="background:{v[k]}"><img src="{uri}" alt=""></div>'
                                           for k in ("team-blue", "seq-3"))
        if echo:
            echo(f"  {model}: done")
        del rm
        gc.collect()
    rows = [f'<tr><th>{slug}</th>' + "".join(f'<td><div class="c">{cells[(slug, i)]}</div></td>'
                                             for i in range(len(settings))) + "</tr>" for slug in slugs]
    head = "<tr><th></th>" + "".join(f"<th>{lab}</th>" for lab, *_ in settings) + "</tr>"
    css = ("body{font:14px system-ui;margin:16px;background:#f3f4f6}table{border-collapse:separate;border-spacing:8px}"
           "th{text-align:left;vertical-align:middle}.c{display:flex;gap:4px}.b{width:110px;height:110px;"
           "display:flex;align-items:flex-end;justify-content:center;border-radius:10px;overflow:hidden}"
           ".b img{width:100%;height:100%;object-fit:contain;object-position:center bottom}"
           ".x{width:224px;color:#b91c1c}")
    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(f"<!doctype html><meta charset=utf-8><title>Cut-out comparison</title><style>{css}</style>"
                        "<h1>Cut-out comparison</h1><p>Pick the column that looks right most often.</p>"
                        f"<table>{head}{''.join(rows)}</table>", encoding="utf-8")
    return len(rows)
