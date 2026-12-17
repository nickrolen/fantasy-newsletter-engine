"""
hub_v2/publish.py -- the new hub in publish mode: the page, gzipped, then
encrypted, inside the new hub's decrypt shell (hub_page.shell_html(...,
"v2")), and every lazy part encrypted by its content.

    build(base, payload, passphrase, salt=..., out_dir=..., live=False) -> report
        out_dir/index.html      the shell with the encrypted bundle
                                {"page": the v2 page, "issues": {file: key},
                                 "cards": the card index's {file, key}}
        out_dir/issues/*.enc    the newsletter archive's files, byte for byte
        out_dir/cards/*.enc     the new cards and their index (below)
        out_dir/photos/*.enc    the headshots (the same files as the current hub's)
        out_dir/parts/*.enc     League's History chips and Awards (below)
        Every file written is scanned (hub_publish.scan_dir) for every manager,
        team and player name, every team picture and every lore marker; a hit
        raises PlaintextLeak. A file in out_dir the build does not write is a
        stray: PublishError (clear_superseded removes an earlier build's
        content-named files first).

LIVE OR SCRATCH (5a). live=False (the default) is a scratch build: it REFUSES
output/hub_publish/ and any league-state path, as before the switch-over.
live=True is the real publisher, called only by scripts/build_hub.run when
config hub.version is "v2": it writes the live hub's directory, with the
league passphrase and the hub's own salt (hub_publish.hub_salt), which that
caller reads; nothing here reads either.

THE SHELL (4b decision 1, built properly in 5a): hub_page.shell_html(bundle,
"v2") -- the current shell's form, stored key and loader, plus "font-src
data:" in its Content-Security-Policy and SHELL_JS_V2, which gunzips a bundle
marked "z": "gzip" and tells a browser without DecompressionStream "This
browser is too old to open the hub. Update iOS or Chrome." instead of "Wrong
passphrase". gz=False (a size comparison only, never written) seals the page
uncompressed in the current hub's shell.

THE NEW CARD'S FILES (4c1; cards=, hub_cards.build's result for the payload):
    cards/<sha16>.enc   one per player: his new card, rendered at build time
                        (card.view -> page_players.card_html), gzipped JSON
                        {"html"}; encrypted by its content
    photos/<sha16>.enc  one per headshot: hub_cards' own rule (the same bytes
                        and the same subkey give the same file as the current
                        hub's)
    cards/<sha16>.enc   the index: {"v": 2, "cards": {key: {"card", "photo"}}},
                        whose file and key ride in the page bundle ("cards"),
                        fetched on the first tap (HUB.cards())
A card tap fetches the index once, then that player's card file and headshot.
The current hub's card files (hub_cards.publish_files) are not touched.

LEAGUE'S HISTORY (4c4): each History chip's HTML (page_league.chip_html),
rendered at build time, gzipped JSON {"html"}, encrypted by its content as
parts/<sha16>.enc. Each chip's file and key ride inside the ENCRYPTED page
(data-part on its pane); HUB.part opens a chip's file on its first tap. A
payload without the History (no side file) builds the page with the chips'
panes empty, saying why: never a plaintext copy.

THE FIRST LOAD (5b): beside History and Awards, these leave index.html as
encrypted parts too (parts/<sha16>.enc, content-keyed, opened by HUB.part):
    the team pages and last week's matchup pages (LAZY_SCREENS; screen_files):
        the page keeps each screen's tag, top bar and "Opening...", with
        data-screen-part; page.lazyScreen opens it on its first show
    each team's full picture (picture_files): the page carries a SMALL copy
        (team_pictures.SMALL_PX, 72: the largest inline TeamMark at 2x); the
        team page's 72 mark carries data-pic, opened with the page
    the title-odds chart (League > Standings: league_files "odds")
    Market > Moves' older budget weeks (market_files; "Show older weeks"),
    and Market > Available's range tables, the default range's too (HUB-B:
    opened when Market is first shown)
    BX1: the matchup Box score (each matchup's frame and each banked night)
        and the Matchups week picker's finished weeks (box_files; the refs
        ride in the matchup pages' Box score panes and on the picker)
The plaintext preview keeps all of them inline.

HUB-C (12-10; Nick: "any change you can make that reduces file sizes, but
doesnt actually take anything OFF the hub itslef, do it!"): nothing on any
screen changes; only how the bytes travel --
    the Players tables: every Detailed group AND the Simple table are lazy
        (players_files), each cut by split_rows between its rows into parts
        of at most PLAYERS_PART_BYTES (45,000, under the 60 KB cap however
        long the list grows); the page opens a table's parts together and
        joins them into the one table (page_players: plParts)
    the fonts: their own files, fonts/<sha16>.woff2 (named by their bytes, so
        a phone keeps them across publishes) and fonts/OFL.txt, their licence;
        the shell preloads them (hub_page.shell_html fonts=) and the page's
        @font-face rules load them (fonts.serve_from_files: font-display
        block, no reflow); the report's first_visit_bytes / repeat_visit_bytes
    the page script without its comment lines and indents (page.
        strip_script_comments)

HUB-C5 (12-10; Nick, 3:50 PM: "Do it now."): two more data blocks leave the
first load, nothing on any screen changes --
    Compare's pick list and its data (compare_files: page_players.
        compare_part_html), opened on Compare's first show (the page's
        cmpReady), in the fewest parts of at most PLAYERS_PART_BYTES (split_items)
    every column's definition (coldefs_files: page.coldefs_html), one part
        fetched right after unlock (the page's colLoad); a header popover
        opened before it lands says "Opening..." and fills in when it does

An ARCHETYPE PREVIEW (build_hub.py --v2 --archetype-preview) is never built in
publish mode: build() refuses a payload that carries one.
"""

from __future__ import annotations

import gzip
import json
import re
from datetime import datetime
from pathlib import Path

class V2PublishError(RuntimeError):
    pass


def shell(bundle_json: str, gz: bool = True, fonts=()) -> str:
    """The new hub's index.html (gz=True), or, for the size comparison only,
    the page sealed plain in the current shell (gz=False; never written).
    fonts (HUB-C): the font files the shell preloads (fonts.served)."""
    from .. import hub_page
    return hub_page.shell_html(bundle_json, "v2" if gz else "v1", fonts if gz else ())


def seal(passphrase: str, inner: bytes, gz: bool, **kw) -> dict:
    """The page bundle: hub_crypto.make_bundle on the (gzipped) inner JSON."""
    from .. import hub_crypto
    if gz:
        b = hub_crypto.make_bundle(passphrase, gzip.compress(inner, 9, mtime=0), **kw)
        b["z"] = "gzip"
        return b
    return hub_crypto.make_bundle(passphrase, inner, **kw)


def open_inner(passphrase: str, bundle: dict) -> dict:
    """What the shell does, in Python (tests): decrypt, gunzip if marked."""
    from .. import hub_crypto
    pt = hub_crypto.open_bundle(passphrase, {k: v for k, v in bundle.items() if k != "z"})
    if bundle.get("z") == "gzip":
        pt = gzip.decompress(pt)
    return json.loads(pt)


def refusal(base, out_dir) -> str:
    from ..hub_publish import scratch_refusal, PUBLISH_RELDIR
    b = Path(base).resolve()
    o = Path(out_dir).resolve()
    live = (b / PUBLISH_RELDIR).resolve()
    if o == live or live in o.parents or o in live.parents:
        return f"{out_dir} is (or holds) the live hub's {PUBLISH_RELDIR}: nothing new is published before the switch-over"
    return scratch_refusal(b, o / "index.html")


def card_photos(base, cards_obj: dict) -> dict:
    """PC1: {key: {"path", "kind"}} -- each card's headshot to serve: his
    cut-out ("cut") unless rejected or missing, else the original ("framed";
    modules/headshot_cutouts.choose). No base: the originals, framed."""
    photos = cards_obj.get("photos") or {}
    if base is None:
        return {k: {"path": v, "kind": "framed"} for k, v in photos.items()}
    from .. import headshot_cutouts
    return headshot_cutouts.choose(base, photos)


def card_css(payload: dict) -> str:
    """PC1: the cards' own stylesheet, once (page_players.card_css; tokens
    filled), for the card index."""
    from . import page_players, tokens
    order = list((payload.get("v2") or {}).get("team_order") or payload["rosters"].keys())
    return tokens.fill(page_players.card_css(order))


def card_html_all(payload: dict, cards_obj: dict, photos: dict = None) -> dict:
    """{key: the new card's HTML} for every Players row with a card. photos
    (card_photos): which headshot each card frames or stands in its band."""
    from . import card, page_players
    photos = card_photos(None, cards_obj) if photos is None else photos
    out = {}
    for k, v in card.views(payload, cards_obj).items():
        v["hero"]["photo"] = (photos.get(k) or {}).get("kind") or "none"
        out[k] = page_players.card_html(v)
    return out


def preview_cards(base, payload: dict, cards_obj: dict) -> dict:
    """The plaintext preview's new cards: {"cards": {key: {"html", "photo":
    a data URI or None}}, "css"} (embedded in DIR/hub_v2_preview.html only)."""
    from .. import headshots
    out = {}
    ph = card_photos(base, cards_obj)
    for k, h in card_html_all(payload, cards_obj, ph).items():
        p = ph.get(k)
        out[k] = {"html": h, "photo": headshots.data_uri(Path(base) / p["path"]) if p else None}
    return {"v": 2, "cards": out, "css": card_css(payload)}


def card_files(base, payload: dict, cards_obj: dict, root_key: bytes, terms=()) -> tuple:
    """({relative path: bytes}, the index's {"file", "key"}, a size report)."""
    import hashlib
    from .. import hub_crypto, hub_cards
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files = {}

    def put(dirname: str, plaintext: bytes) -> dict:
        k, blob = hub_crypto.seal_by_content(K, plaintext, terms)
        rel = f"{dirname}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        return {"file": rel, "key": hub_crypto.b64(k)}

    idx, card_sizes, photo_sizes = {}, [], []
    phs = card_photos(base, cards_obj)                              # PC1: cut-outs where there are
    for k, h in sorted(card_html_all(payload, cards_obj, phs).items()):
        ref = put(hub_cards.CARD_DIR, hub_cards._gz({"html": h}))
        card_sizes.append(len(files[ref["file"]]))
        ph = phs.get(k)
        pref = None
        if ph:
            pref = put(hub_cards.PHOTO_DIR, (Path(base) / ph["path"]).read_bytes())
            photo_sizes.append(len(files[pref["file"]]))
        idx[k] = {"card": ref, "photo": pref}
    ref = put(hub_cards.CARD_DIR, hub_cards._gz({"v": 2, "cards": idx, "css": card_css(payload)}))
    srt = sorted(card_sizes)
    rep = {"cards": len(idx), "index_bytes": len(files[ref["file"]]),
           "card_bytes_median": srt[len(srt) // 2] if srt else 0, "card_bytes_max": srt[-1] if srt else 0,
           "photo_bytes_median": sorted(photo_sizes)[len(photo_sizes) // 2] if photo_sizes else 0,
           "photo_bytes_max": max(photo_sizes) if photo_sizes else 0,
           "cutouts": sum(1 for v in phs.values() if v["kind"] == "cut"),
           "photos": len(photo_sizes), "files": len(files)}
    return files, ref, rep


PART_DIR = "parts"


def league_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """({relative path: bytes}, {chip: {"file", "key"}}, a size report) for
    League's History chips (4c4), its Awards segment (4c5) and its Money
    segment (MV1), from the view model."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import page as _page, page_league
    lg = vm.get("league") or {}
    h = lg.get("history")
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, refs, sizes = {}, {}, {}

    def put(key, html):
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": html}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        sizes[key] = len(blob)
        return {"file": rel, "key": hub_crypto.b64(k)}

    def season_refs(model, which):
        """5d1 s.8: each past season of a picker list, its own part (its ref
        rides inside the list's part, so it is opened only when picked)."""
        return {se: put(f"{which}:{se}", html) for se, html in page_league.past_seasons(model, which).items()}
    htmls = {}
    if lg.get("awards") is not None:                 # 4c5: the Awards segment, one more part
        htmls["awards"] = page_league.awards_html(lg["awards"], _page._mono, _page._chart, _page.INFO,
                                                  season_refs(lg["awards"], "potw"))
    if lg.get("money") is not None:                  # MV1: the Money segment, one more part
        htmls["money"] = page_league.money_html(lg["money"], _page._mono)
    if lg.get("chart") is not None:                  # 5b: the title-odds chart, one more
        htmls["odds"] = page_league.odds_html(lg, _page._chart)
        for r in page_league.other_races(lg):        # HL1: Playoffs and Cup, each its own part, opened when picked
            htmls[f"odds-{r['key']}"] = page_league.odds_html(lg, _page._chart, r["key"])
    if page_league.finish_html(lg, _page._mono):     # 12-08: the finish card under it, one more
        htmls["finish"] = page_league.finish_html(lg, _page._mono)
    for chip, _lab in (h["chips"] if h else []):
        sr = season_refs(h[chip], chip) if chip in page_league.SEASONAL else None
        htmls[chip] = page_league.chip_html(h, chip, _page._mono, sr)
    if not htmls:
        return {}, {}, None
    for key, html in htmls.items():
        refs[key] = put(key, html)
    return files, refs, {"parts": len(files), "bytes": sizes, "largest": max(sizes.values()) if sizes else 0}


def picture_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """5b: ({relative path: bytes}, {manager: {"file", "key"}}) -- each team's
    full picture (vm["pictures_big"]: the page carries its small copy
    inline) as one encrypted part, gzipped JSON {"pic": its data URI},
    opened when that team's page opens (page.bigPic). The refs ride inside
    the ENCRYPTED page, on the team page's 72 TeamMark (data-pic)."""
    import hashlib
    from .. import hub_crypto, hub_cards
    big = vm.get("pictures_big") or []
    if not big:
        return {}, {}
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, refs = {}, {}
    for p in big:
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"pic": p["uri"]}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        refs[p["m"]] = {"file": rel, "key": hub_crypto.b64(k)}
    return files, refs


def market_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """5b: ({relative path: bytes}, {"moves_older": ref}) -- Market > Moves'
    older budget weeks (page_market.moves_older_html), one encrypted part
    opened on "Show older weeks"; the latest week stays in the page."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import page_market
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, refs = {}, {}
    html = page_market.moves_older_html(((vm.get("market") or {}).get("moves")) or {})
    if html:
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": html}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        refs["moves_older"] = {"file": rel, "key": hub_crypto.b64(k)}
    # 5d2 s.4: each range, one encrypted part (opened when picked). HUB-B (12-09): the
    # default range too (50 rows; opened when Market is first shown), so the first load
    # carries none of Available's rows
    rg = (((vm.get("market") or {}).get("available") or {}).get("ranges")) or {}
    for t in rg.get("tabs") or []:
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": page_market.range_table(
            t, t["key"] == rg.get("default"))}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        refs.setdefault("ranges", {})[t["key"]] = {"file": rel, "key": hub_crypto.b64(k)}
    # AR1: each team's Advice page (the grid, the chips' lists, every move's grid and tiles),
    # one encrypted part opened when the team is shown; nothing of it in the first load
    av = ((vm.get("market") or {}).get("advice")) or {}
    if av.get("teams") and not (av.get("error") or av.get("empty")):
        from . import page_advice
        mark = _goal_mark()
        for m in av["order"]:
            html = page_advice.team_html(av["teams"][m], mark)
            k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": html}), terms)
            rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
            files[rel] = blob
            refs.setdefault("advice", {})[m] = {"file": rel, "key": hub_crypto.b64(k)}
    return files, refs


def _goal_mark():
    """The goal cards' TeamMark: the page's own (page._mono), so a part's card
    looks like the page's."""
    from . import page
    return lambda t: page._mono(t)


PLAYERS_PART_BYTES = 45_000                     # HUB-C: each Players part, as served (well under LAZY_CAP_BYTES)
SEAL_OVERHEAD = 12 + 16                          # a sealed part: the IV and AES-GCM's tag around the gzip


def sealed_bytes(html: str) -> int:
    """The bytes a part holding html is served as (hub_cards._gz, then
    hub_crypto.seal_by_content: exact, without sealing)."""
    from .. import hub_cards
    return len(hub_cards._gz({"html": html})) + SEAL_OVERHEAD


_ROW_END = re.compile(r"</tr>(?=<tr[ >])")


def split_rows(html: str, limit: int = None) -> list:
    """HUB-C: a lazy table's HTML as the fewest pieces, cut only between two
    of its rows, each piece's part served within limit; joined in order they
    are html exactly (the page joins them into the one table). One piece when
    the whole fits. The cuts split the rows into equal counts; a piece over
    the limit (gzip packs a shorter piece less well) adds one more piece. No
    cut fits (a single row over the limit): V2PublishError. limit: default
    PLAYERS_PART_BYTES (read at the call)."""
    limit = PLAYERS_PART_BYTES if limit is None else limit
    if sealed_bytes(html) <= limit:
        return [html]
    cuts = [m.end() for m in _ROW_END.finditer(html)]
    for n in range(2, len(cuts) + 2):
        at = sorted({cuts[(k * (len(cuts) + 1)) // n - 1] for k in range(1, n)})
        pieces = [html[a:b] for a, b in zip([0] + at, at + [len(html)])]
        if all(sealed_bytes(x) <= limit for x in pieces):
            return pieces
    raise V2PublishError(f"a table no cut between its rows brings under {limit:,} bytes a part")


def split_items(items: list, html_of, limit: int = None) -> list:
    """HUB-C5: split_rows' rule for a lazy piece built item by item (Compare's
    players): [html_of(chunk, first)] for the fewest chunks, cut into equal
    counts in the items' order, each piece's part served within limit. A
    single item over the limit: V2PublishError. limit: default
    PLAYERS_PART_BYTES (read at the call)."""
    limit = PLAYERS_PART_BYTES if limit is None else limit
    n = len(items)
    for k in range(1, n + 1):
        at = [(j * n) // k for j in range(k + 1)]
        pieces = [html_of(items[a:b], j == 0) for j, (a, b) in enumerate(zip(at, at[1:]))]
        if all(sealed_bytes(x) <= limit for x in pieces):
            return pieces
    raise V2PublishError(f"a list no cut between its items brings under {limit:,} bytes a part")


def compare_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """HUB-C5: ({relative path: bytes}, [ref, ...] or None, {part name:
    bytes}) -- Compare's pick list and its data (the preview's #v2-cmp), as
    page_players.compare_part_html pieces cut by split_items (in the list's
    order; the page opens them together on Compare's first show). Part names:
    "compare", then "compare#2"... The pick list and the data must name the
    same players in the same order (they are built together: view.players)."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import page_players
    pv = vm.get("players") or {}
    rows = pv.get("pick") or []
    if not rows or not pv.get("cmp_json"):
        return {}, None, {}
    cmp = json.loads(pv["cmp_json"])
    if list(cmp["rows"]) != [r["key"] for r in rows]:
        raise V2PublishError("Compare's data and its pick list name different players")
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, refs, sizes = {}, [], {}
    for n, piece in enumerate(split_items(rows, lambda chunk, first: page_players.compare_part_html(chunk, cmp, first))):
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": piece}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        refs.append({"file": rel, "key": hub_crypto.b64(k)})
        sizes["compare" if n == 0 else f"compare#{n + 1}"] = len(blob)
    return files, refs, sizes


def coldefs_files(root_key: bytes, terms=()) -> tuple:
    """HUB-C5: ({relative path: bytes}, ref, bytes) -- every column's
    definition (page.coldefs_html, the preview's #v2-coldefs exactly), one
    part, fetched right after unlock (the page's colLoad)."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import page as _page
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": _page.coldefs_html()}), terms)
    rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
    return {rel: blob}, {"file": rel, "key": hub_crypto.b64(k)}, len(blob)


def players_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """5d2 s.3: ({relative path: bytes}, {group: [ref, ...]}, {part name:
    bytes}) -- each of the Players tab's Detailed groups (page_players.
    group_html), opened on its chip's first tap, and (HUB-C) the Simple table
    (page_players.simple_table_html, key "simple"), opened on the Players
    screen's first show. Each is cut by split_rows into parts of at most
    PLAYERS_PART_BYTES (in the table's order; the page opens them together
    and joins them into the one table). Part names: the group's key, then
    "<key>#2", "<key>#3"... for its further parts."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import page_players
    pv = vm.get("players") or {}
    det = pv.get("detail")
    tables = [(g["key"], page_players.group_html(g, det)) for g in (det or {}).get("groups") or []]
    if pv.get("rows_default") is not None:
        tables.append(("simple", page_players.simple_table_html(pv)))
    if not tables:
        return {}, {}, {}
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, refs, sizes = {}, {}, {}
    for key, html in tables:
        for n, piece in enumerate(split_rows(html)):
            k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": piece}), terms)
            rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
            files[rel] = blob
            refs.setdefault(key, []).append({"file": rel, "key": hub_crypto.b64(k)})
            sizes[key if n == 0 else f"{key}#{n + 1}"] = len(blob)
    return files, refs, sizes


def stats_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """TS2: ({relative path: bytes}, {manager: the Stats frame's ref}, a size
    report) -- Team > Stats, every chip of every season as one encrypted part
    (page_stats.parts_html: one per season, team and chip, and one per season
    and chip for All teams), and each team's frame (page_stats.frame_html:
    the chips, the season picker, the switch and every chip part's ref) as
    one more. The frame's ref rides inside the team screen's own encrypted
    part (page_stats.pane, data-ts-ref): nothing reaches the first load. A
    run whose Team > Stats failed (v2.tstats.error) builds none; the tab says
    why."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import page_stats
    tsd = vm.get("tstats") or {}
    if tsd.get("error") or not tsd.get("seasons"):
        return {}, {}, None
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, sizes = {}, {}

    def put(key, html):
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": html}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        sizes[key] = len(blob)
        return {"file": rel, "key": hub_crypto.b64(k)}
    prefs = {pid: put(pid, html) for pid, html in page_stats.parts_html(vm).items()}
    refs = {tp["m"]: put(f"frame:{tp['m']}", page_stats.frame_html(tp["m"], tp["team"], tsd, prefs.get))
            for tp in vm.get("team_pages") or []}
    chip_sizes = [n for k, n in sizes.items() if not k.startswith("frame:")]
    return files, refs, {"parts": len(sizes), "files": len(files), "bytes": sum(sizes.values()),
                         "largest": max(sizes.values()) if sizes else 0,
                         "largest_part": max(sizes, key=sizes.get) if sizes else None,
                         "chip_median": sorted(chip_sizes)[len(chip_sizes) // 2] if chip_sizes else 0,
                         "frames": {k[6:]: n for k, n in sizes.items() if k.startswith("frame:")}}


def front_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """FO1: ({relative path: bytes}, {manager: his part's ref}, a size
    report) -- Teams > Front office, one encrypted part per team
    (front_office.part_html, its CSS inside). Each ref rides inside the team
    screen's own encrypted part (front_office.pane, data-part): nothing
    reaches the first load. A run whose Front office failed (v2.front.error)
    builds none; the segment says why."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import front_office
    fo = vm.get("front") or {}
    if fo.get("error") or not fo.get("teams"):
        return {}, {}, None
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, refs, sizes = {}, {}, {}
    for m, html in front_office.parts_html(vm).items():
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": html}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        refs[m] = {"file": rel, "key": hub_crypto.b64(k)}
        sizes[m] = len(blob)
    return files, refs, {"parts": len(sizes), "bytes": sum(sizes.values()), "largest": max(sizes.values()),
                         "teams": sizes}


def box_files(vm: dict, root_key: bytes, terms=()) -> tuple:
    """BX1: ({relative path: bytes}, a size report) -- the matchup Box score
    (page_box.build_parts: each matchup's frame and each night, one
    encrypted part each; the frame's ref rides in its matchup page's Box
    score pane, data-part) and the Matchups week picker (page_box.build_weeks:
    each finished week's cards, and the matchup pages of weeks before last
    week, one part a week; its ref rides on the picker's option). Fills
    vm["box"]["refs"] and vm["mweeks"]["refs"] for page.render. Nothing
    reaches the first load but the refs."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from . import page_box
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, sizes = {}, {}

    def put(key, html):
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": html}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        sizes[key] = len(blob)
        return {"file": rel, "key": hub_crypto.b64(k)}
    refs = page_box.build_parts(vm, put)
    if vm.get("box") is not None:
        vm["box"]["refs"] = refs
    wrefs = page_box.build_weeks(vm, put)
    if vm.get("mweeks") is not None:
        vm["mweeks"]["refs"] = wrefs
    box_sizes = [n for k, n in sizes.items() if not k.startswith("week:")]
    week_sizes = {k[5:]: n for k, n in sizes.items() if k.startswith("week:")}
    return files, {"parts": len(sizes), "files": len(files), "bytes": sum(sizes.values()),
                   "box_parts": len(box_sizes), "box_bytes": sum(box_sizes),
                   "box_largest": max(box_sizes) if box_sizes else 0,
                   "box_largest_part": max((k for k in sizes if not k.startswith("week:")), key=sizes.get, default=None),
                   "frames": {k[:-6]: n for k, n in sizes.items() if k.endswith(":frame")},
                   "weeks": week_sizes, "weeks_bytes": sum(week_sizes.values())}


LAZY_SCREENS = ("team pages", "this week's matchup pages", "last week's matchup pages",
                "next week's matchup previews", "manager cards")


def lazy_routes(vm: dict) -> set:
    """5b: the screens that leave the published first load (LAZY_SCREENS):
    every team page and last week's matchup pages. R1 (12-14): this week's
    matchup pages too (the Summary's night chart and timeline ride in the
    matchup's own part, not the first load)."""
    return ({tp["route"] for tp in vm.get("team_pages") or []}
            | {mu["route"] for mu in vm.get("matchups") or []}
            | {lc["route"] for lc in ((vm.get("last") or {}).get("cards") or [])}
            | {c["route"] for c in ((vm.get("next_week") or {}).get("cards") or [])}       # 5d2
            | {f"manager/{m}" for m in ((vm.get("managers") or {}).get("order") or [])})    # MC2


def screen_files(vm: dict, html: str, root_key: bytes, terms=()) -> tuple:
    """5b: (the page with each lazy screen's ref filled in, {relative path:
    bytes}, {route: bytes}) -- each screen page.render left out
    (vm["_screen_html"]) sealed as one part, gzipped JSON {"html"}."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from .text import clean
    from . import page as _page
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, sizes = {}, {}
    for n, sc in enumerate(vm.get("_screen_html") or []):
        k, blob = hub_crypto.seal_by_content(K, hub_cards._gz({"html": sc["html"]}), terms)
        rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
        files[rel] = blob
        sizes[sc["route"]] = len(blob)
        tok = _page.LAZY_TOKEN.format(n=n)
        if html.count(tok) != 1:
            raise V2PublishError(f"the lazy screen {sc['route']}: its placeholder is not in the page once")
        html = html.replace(tok, clean(json.dumps({"file": rel, "key": hub_crypto.b64(k)}, separators=(",", ":"))))
    return html, files, sizes


CONTENT_DIRS = ("cards", "photos", PART_DIR, "fonts")   # HUB-C: + the font files
LAZY_CAP_BYTES = 60_000                         # design/league-hub/README.md: each lazy file as served


def budget_bytes(base=None) -> int:
    """hub.first_load_budget_kb (1 KB = 1,000 bytes), the engine's config."""
    from ..data_loader import _LEAGUE_CONFIG
    return int(_LEAGUE_CONFIG["hub"]["first_load_budget_kb"]) * 1000


def target_bytes(cfg: dict = None) -> int:
    """hub.first_load_target_bytes (AG3a): the first load's TARGET, in bytes,
    below the budget -- the line the hub is kept under so the budget is never
    the thing that stops a night's publish. Read by the publish check (which
    prints it beside the budget) and by the two tests that hold the first load
    to it. Required: missing, not a whole number above 0, or above the budget
    RAISES."""
    if cfg is None:
        from ..data_loader import _LEAGUE_CONFIG as cfg
    hub = cfg.get("hub") or {}
    if "first_load_target_bytes" not in hub:
        raise V2PublishError("config hub.first_load_target_bytes is missing (the first load's target, in bytes)")
    v = hub["first_load_target_bytes"]
    if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
        raise V2PublishError(f"config hub.first_load_target_bytes must be a whole number of bytes above 0, not {v!r}")
    budget = int(hub["first_load_budget_kb"]) * 1000
    if v > budget:
        raise V2PublishError(f"config hub.first_load_target_bytes ({v:,}) is above the budget ({budget:,}): "
                             "the target sits below it")
    return v


def build(base, payload: dict, passphrase: str, *, salt: bytes, out_dir=None, iterations: int = None,
          terms=None, now: datetime = None, gz: bool = True, cards: dict = None, live: bool = False,
          pictures=None, strict_issues: bool = None) -> dict:
    """Write the new hub's publish directory and scan it (module doc).
    out_dir: required for a scratch build; live=True writes
    output/hub_publish/ (out_dir None) or out_dir. pictures: the team
    pictures' data URIs (team_pictures.data_uris), read here when None.
    strict_issues (default: live): every issue the payload lists must be in
    the archive, as the current hub's build requires; a scratch measurement
    of a made-up payload may list issues no archive holds."""
    from .. import hub_archive, hub_crypto, hub_publish
    from . import view, page, fonts as hub_fonts
    base = Path(base)
    if out_dir is None:
        if not live:
            raise V2PublishError("a scratch build needs out_dir (live=False)")
        out_dir = hub_publish.publish_dir(base)
    why = hub_publish.scratch_refusal(base, Path(out_dir) / "index.html") if live else refusal(base, out_dir)
    if why:
        raise V2PublishError(why)
    if ((payload.get("v2") or {}).get("ratings") or {}).get("preview"):
        raise V2PublishError("this payload carries an archetype preview (--archetype-preview): a preview is "
                             "never built in publish mode")
    out = Path(out_dir)
    gen = datetime.fromisoformat(payload["generated_at"])
    if pictures is None:
        from .. import team_pictures
        pictures, _notes = team_pictures.data_uris(base, list((payload.get("v2") or {}).get("team_order") or []))
    vm = view.build(payload, mode="publish", now=now or datetime.now(gen.tzinfo), pictures=pictures, player_cards=cards,
                    base=base)
    idx = hub_archive.verify(base)
    by_file = {e["enc"]: e for e in idx["issues"]}
    nl = payload["newsletter"]
    for i in ([nl["current"]] if nl["current"] else []) + list(nl["archive"]):
        if i["file"] not in by_file and (live if strict_issues is None else strict_issues):
            raise V2PublishError(f"the payload lists issue {i['file']}, which the archive does not hold: "
                                 "rebuild the payload (python scripts/build_hub_state.py)")
    terms = terms if terms is not None else hub_publish.scan_terms(base)
    kw = {"salt": salt} if iterations is None else {"salt": salt, "iterations": iterations}
    inner_obj = {"page": None, "issues": {f: e["key_b64"] for f, e in by_file.items()}}
    cfiles, crep = {}, None
    root = hub_crypto.derive_key(passphrase, salt, kw.get("iterations", hub_crypto.ITERATIONS))
    try:
        lfiles, lrefs, lrep = league_files(vm, root, terms)
    except hub_crypto.SealExhausted as e:
        raise hub_publish.PlaintextLeak(str(e)) from None
    try:
        pfiles, prefs = picture_files(vm, root, terms)
        mfiles, mrefs = market_files(vm, root, terms)
        plfiles, plrefs, plsizes = players_files(vm, root, terms)          # 5d2
        tsfiles, tsrefs, tsrep = stats_files(vm, root, terms)              # TS2
        bxfiles, bxrep = box_files(vm, root, terms)                         # BX1
        fofiles, forefs, forep = front_files(vm, root, terms)               # FO1
        cmfiles, cmrefs, cmsizes = compare_files(vm, root, terms)          # HUB-C5
        cdfiles, cdref, cdsize = coldefs_files(root, terms)                # HUB-C5
    except hub_crypto.SealExhausted as e:
        raise hub_publish.PlaintextLeak(str(e)) from None
    for tp in vm.get("team_pages") or []:          # 5b: the full picture rides on the 72 TeamMark
        if tp["m"] in prefs:
            tp["team"]["pic_ref"] = prefs[tp["m"]]
        tp["stats_ref"] = tsrefs.get(tp["m"])      # TS2: the Stats frame, inside the team screen's part
        tp["front_ref"] = forefs.get(tp["m"])      # FO1: the Front office, the same way
    if vm.get("market") is not None:
        vm["market"]["parts"] = mrefs
    vm["league"]["parts"] = lrefs
    vm["players"]["parts"] = plrefs
    vm["players"]["cmp_parts"] = cmrefs           # HUB-C5: Compare's pick list and data (None: inline)
    vm["coldefs_ref"] = cdref                     # HUB-C5: the column definitions
    vm["league"]["history"] = None                # never in the page itself: only its encrypted files
    vm["league"]["awards_html"] = None            # 4c5: nor the Awards segment
    vm["league"]["money_html"] = None             # MV1: nor the Money segment
    vm["lazy_screens"] = lazy_routes(vm)
    html = page.render(vm)
    ffiles, fonts_served = {}, []
    if gz:                                        # HUB-C: the fonts as their own files, preloaded by the shell
        fs = hub_fonts.served()
        html = hub_fonts.serve_from_files(html, fs["hrefs"])
        ffiles, fonts_served = fs["files"], fs["fonts"]
        html = page.strip_script_comments(html)   # HUB-C: the page script's comment lines and indents
    try:
        html, sfiles, ssizes = screen_files(vm, html, root, terms)
    except hub_crypto.SealExhausted as e:
        raise hub_publish.PlaintextLeak(str(e)) from None
    inner_obj["page"] = html
    cfiles.update(sfiles)
    cfiles.update(lfiles)
    cfiles.update(pfiles)
    cfiles.update(mfiles)
    cfiles.update(plfiles)
    cfiles.update(tsfiles)
    cfiles.update(bxfiles)
    cfiles.update(fofiles)
    cfiles.update(cmfiles)                        # HUB-C5
    cfiles.update(cdfiles)
    cfiles.update(ffiles)                         # HUB-C: fonts/<sha16>.woff2 and fonts/OFL.txt
    if cards is not None:
        try:
            files2, cref, crep = card_files(base, payload, cards, root, terms)
        except hub_crypto.SealExhausted as e:
            raise hub_publish.PlaintextLeak(str(e)) from None
        except Exception as e:                       # noqa: BLE001 -- the cards fail softly; nothing written yet
            raise hub_publish.CardFilesError(f"{type(e).__name__}: {e}") from None
        cfiles.update(files2)
        inner_obj["cards"] = cref
    inner = json.dumps(inner_obj, separators=(",", ":")).encode("utf-8")
    for attempt in range(1, hub_publish.MAX_RESEAL + 1):
        bundle = seal(passphrase, inner, gz, **kw)
        sh = shell(hub_crypto.bundle_json(bundle), gz, fonts_served).encode("utf-8")
        if not hub_publish.hits(sh, terms):
            break
    else:
        raise hub_publish.PlaintextLeak("the v2 shell matched a scan term after every re-encryption")
    issue_files = {f"issues/{f}": (hub_archive.archive_dir(base) / f).read_bytes() for f in by_file}
    expected = {"index.html"} | set(issue_files) | set(cfiles)
    if out.exists():
        stray = sorted(str(q.relative_to(out)).replace("\\", "/") for q in out.rglob("*")
                       if q.is_file() and str(q.relative_to(out)).replace("\\", "/") not in expected)
        if stray:
            raise hub_publish.PublishError(f"{out} holds files the build does not write: {stray}. Nothing but "
                                           "the shell, the encrypted issues and the encrypted parts may be "
                                           "published")
    out.mkdir(parents=True, exist_ok=True)
    hub_publish._write_if_changed(out / "index.html", sh)
    for f, b in list(issue_files.items()) + list(cfiles.items()):
        hub_publish._write_if_changed(out / f, b)
    scan = hub_publish.scan_dir(out, terms)
    if scan["hits"]:
        raise hub_publish.PlaintextLeak(f"plaintext in {out}: {scan['hits']}")
    sizes = {f: (out / f).stat().st_size for f in scan["files"]}
    # the other variant's size, for the comparison (never written)
    other = len(shell(hub_crypto.bundle_json(seal(passphrase, inner, not gz, **kw)), not gz).encode("utf-8"))
    budget = budget_bytes(base)
    lazy = {f: n for f, n in sizes.items() if f != "index.html"}
    over_cap = sorted(f for f, n in lazy.items() if n > LAZY_CAP_BYTES and not f.startswith("issues/"))
    font_bytes = sum(sizes[f] for f in fonts_served)
    return {"dir": str(out), "files": scan["files"], "sizes": sizes, "terms": len(terms), "reseals": attempt - 1,
            "gzip": gz, "live": live, "card_files": crep, "league_parts": lrep, "players_parts": plsizes,
            "compare_parts": cmsizes, "coldefs_part": cdsize,                                 # HUB-C5
            "picture_parts": {m: (out / r["file"]).stat().st_size for m, r in prefs.items()},
            "market_parts": {k: (out / r["file"]).stat().st_size for k, r in mrefs.items() if k not in ("ranges", "advice")},
            "market_range_parts": {k: (out / r["file"]).stat().st_size for k, r in (mrefs.get("ranges") or {}).items()},
            "advice_team_parts": {k: (out / r["file"]).stat().st_size for k, r in (mrefs.get("advice") or {}).items()},
            "screen_parts": ssizes, "stats_parts": tsrep, "box_parts": bxrep,
            "front_parts": forep,
            "iterations": bundle["iter"], "bundle_salt": bundle["salt"],
            "budget_bytes": budget, "over_budget": len(sh) > budget, "lazy_cap_bytes": LAZY_CAP_BYTES,
            "over_cap": over_cap, "font_files": {f: sizes[f] for f in ffiles},
            # HUB-C: the first visit fetches index.html and the preloaded fonts; a repeat visit index.html
            # alone (the fonts' names change only with their bytes: the phone's cache answers, or a 304)
            "first_visit_bytes": len(sh) + font_bytes, "repeat_visit_bytes": len(sh),
            **measure(html, len(sh), other if gz else len(sh), inner)}


def clear_superseded(out) -> list:
    """hub_publish.clear_superseded for the new hub's content folders too
    (cards, photos, parts): an earlier build's files, each named by its own
    bytes' hash, removed before a build into a directory that persists."""
    from .. import hub_publish
    return hub_publish.clear_superseded(out, dirs=CONTENT_DIRS)


def measure(html: str, served: int, served_plain: int, inner: bytes) -> dict:
    """The size report: index.html as served (gzipped bundle, and as the shell
    is today), the page, and the fonts' share: their bytes in the gzipped
    bundle as served (base64 data barely compresses), and in the plain one."""
    fonts = re.findall(r"data:font/woff2;base64,[A-Za-z0-9+/=]+", html)
    flen = sum(len(m) for m in fonts)
    without = inner
    for m in fonts:
        without = without.replace(m.encode("ascii"), b"")
    gz_with = len(gzip.compress(inner, 9, mtime=0))
    gz_without = len(gzip.compress(without, 9, mtime=0))
    return {"served_bytes": served, "served_plain_bytes": served_plain,
            "page_bytes": len(html.encode("utf-8")), "inner_bytes": len(inner),
            "fonts_in_page_bytes": flen, "fonts_served_plain_bytes": flen * 4 // 3,
            "fonts_served_bytes": (gz_with - gz_without) * 4 // 3}
