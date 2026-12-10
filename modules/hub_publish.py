"""
hub_publish.py -- the hub's publish directory and the plaintext scan
(Step 1b; design s.3, invariant 4).

    output/hub_publish/                 (ignored; excluded from the manifest:
      index.html                         regenerable)
      issues/weekNN-<sha12>.enc         copied byte for byte from the archive
      cards/<sha16>.enc                 the player cards (task 40, modules/hub_cards):
                                        the card bundle, and each player's earlier
                                        seasons; encrypted by content
      photos/<sha16>.enc                each headshot, encrypted by content

index.html is the decrypt shell (hub_page.shell_html) carrying the page
bundle: {"page": the rendered hub, "issues": {file: its key}, "cards": the
card bundle's {file, key}}, encrypted with the passphrase's key (hub_crypto).
Nothing else may be in the directory: a card or headshot file this build does
not list is a stray like any other (PublishError). Card and headshot files are
named by a hash of their bytes and are the same bytes for the same content,
so the publish directory changes only where a card or photo did.

THE SCAN (scan_dir): every file in the directory, as bytes, for every manager
name, team name, rostered player name (config/ROSTERS.json) and PLAYERLIST
name, each also HTML-escaped, the lore marker "<!-- lore:" and every lore id
in output/lore_for_drafting.json. Exact, case-sensitive substrings. Any hit
fails the build.

Ciphertext is random, and a short name ("Nick") can turn up in random bytes
by chance (about once in a hundred builds for the base64 page bundle). That
is not a leak, but the scan cannot tell, so the bundle is re-encrypted with a
fresh IV until it is clean, before anything is written, and
archive_issue does the same for an issue at archive time. The scan itself is
never relaxed.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Iterable, List, Set

PUBLISH_RELDIR = Path("output") / "hub_publish"
LORE_MARKER = "<!-- lore:"
MAX_RESEAL = 20


class PlaintextLeak(RuntimeError):
    pass


class PublishError(RuntimeError):
    pass


class CardFilesError(PublishError):
    """The player cards' files could not be made (task 40; 11-12: the cards
    fail softly). Raised BEFORE any file is written, so the caller can build
    the hub again without cards (scripts/build_hub.run). Never for plaintext
    in a published file: that is PlaintextLeak, which stops the hub."""


def publish_dir(base_path=".") -> Path:
    return Path(base_path) / PUBLISH_RELDIR


def scan_terms(base_path=".", data=None) -> List[str]:
    """Every string that must never appear in a published file."""
    base = Path(base_path)
    from .data_loader import MANAGERS, MANAGER_TO_TEAM
    terms: Set[str] = set(MANAGERS) | set(MANAGER_TO_TEAM.values())
    rp = base / "config" / "ROSTERS.json"
    if not rp.is_file():
        raise PublishError("config/ROSTERS.json is missing: the plaintext scan needs every rostered name")
    for names in (json.loads(rp.read_text(encoding="utf-8")).get("rosters") or {}).values():
        terms.update(names)
    import pandas as pd
    pl = base / "data" / "PLAYERLIST.xlsx"
    if not pl.is_file():
        raise PublishError("data/PLAYERLIST.xlsx is missing: the plaintext scan reads its names")
    terms.update(str(n) for n in pd.read_excel(pl)["player_name"].dropna())
    terms.add(LORE_MARKER)
    # 4c3: the team pictures (the managers' own images) never reach a published
    # file unencrypted: a slice of each one's base64, the form the page carries
    from . import team_pictures
    terms.update(team_pictures.scan_terms(base))
    lp = base / "output" / "lore_for_drafting.json"
    if not lp.is_file():
        raise PublishError("output/lore_for_drafting.json is missing: the scan checks every lore id")
    for e in json.loads(lp.read_text(encoding="utf-8")).get("entries", []):
        if e.get("id"):
            terms.add(str(e["id"]))
    out = set()
    for t in terms:
        t = str(t).strip()
        if len(t) >= 3:
            out.add(t)
            out.add(html.escape(t))
    return sorted(out)


def hits(data: bytes, terms: Iterable[str]) -> List[str]:
    return [t for t in terms if t.encode("utf-8") in data]


def scan_dir(path: Path, terms: Iterable[str], skip=()) -> dict:
    """{relative file: [terms found]} for every file under `path`. skip: names
    of top-level directories left out (scripts/hub_deploy.py: ".git", which is
    never pushed as files)."""
    terms = list(terms)
    found = {}
    files = sorted(p for p in Path(path).rglob("*")
                   if p.is_file() and p.relative_to(path).parts[0] not in skip)
    for f in files:
        h = hits(f.read_bytes(), terms)
        if h:
            found[str(f.relative_to(path)).replace("\\", "/")] = h
    return {"files": [str(f.relative_to(path)).replace("\\", "/") for f in files], "hits": found}


def scratch_refusal(base_path, out) -> str:
    """Why `out` may not take a scratch write, or "" when it may: a path in
    the league state (config/STATE_MANIFEST.json) is the nightly run's."""
    from . import state_manifest
    base = Path(base_path).resolve()
    o = Path(out).resolve()
    try:
        rel = o.relative_to(base).as_posix()
    except ValueError:
        return ""
    if state_manifest.load(base).contains(rel):
        return f"{rel} is league state (config/STATE_MANIFEST.json): a scratch build writes elsewhere"
    return ""


def _write_if_changed(path: Path, data: bytes) -> None:
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


SALT_REL = Path("output") / "hub_salt.json"


def hub_salt(base_path, create: bool = True) -> bytes:
    """The hub's PBKDF2 salt, the same for every build (league state,
    output/hub_salt.json). With the salt fixed, the key a phone derived from
    the passphrase stays valid across nightly builds; it stops working only
    when the passphrase changes, and then the page just asks again (the
    shell drops a stored key that fails to decrypt). Created once, at the
    first build that has none; a malformed file raises."""
    from . import hub_crypto
    p = Path(base_path) / SALT_REL
    if p.is_file():
        try:
            salt = hub_crypto.unb64(json.loads(p.read_text(encoding="utf-8"))["salt"])
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise PublishError(f"{SALT_REL} is malformed ({e}): fix it or remove it to start a new "
                               "salt (every phone then asks for the passphrase once)") from None
        if len(salt) != hub_crypto.SALT_BYTES:
            raise PublishError(f"{SALT_REL} holds a {len(salt)}-byte salt, not {hub_crypto.SALT_BYTES}")
        return salt
    if not create:
        raise PublishError(f"{SALT_REL} is missing")
    salt = hub_crypto.new_salt()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"salt": hub_crypto.b64(salt),
                               "_comment": "The hub's PBKDF2 salt (modules/hub_publish.hub_salt). "
                                           "Keep it: a new one makes every phone ask again."},
                              indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return salt


def build(base_path, payload: dict, passphrase: str, *, terms: List[str] = None,
          iterations: int = None, now=None, out_dir=None, cards: dict = None) -> dict:
    """Write the publish directory and scan it. Returns a report; raises
    PlaintextLeak on any hit, PublishError on a stray file. out_dir: write
    there instead of output/hub_publish/ (a scratch build: scripts/build_hub.py
    --out-dir). cards (task 40): hub_cards.build's result for this payload;
    required when the payload lists cards."""
    from . import hub_archive, hub_page, hub_crypto, hub_cards
    base = Path(base_path)
    listed = (payload.get("cards") or {}).get("players") or {}
    if listed and cards is None:
        raise PublishError("the payload lists player cards and none were given: build them "
                           "(modules/hub_cards.build)")
    if cards is not None:
        try:
            hub_cards.check_against(payload, cards)
        except hub_cards.CardsError as e:
            raise CardFilesError(str(e)) from None
    idx = hub_archive.verify(base)
    by_file = {e["enc"]: e for e in idx["issues"]}
    nl = payload["newsletter"]
    for i in ([nl["current"]] if nl["current"] else []) + list(nl["archive"]):
        if i["file"] not in by_file:
            raise PublishError(f"the payload lists issue {i['file']}, which the archive does not hold: "
                               "rebuild the payload (python scripts/build_hub_state.py)")
    terms = terms if terms is not None else scan_terms(base)
    page = hub_page.render(payload, now=now, mode="publish")
    kw = {} if iterations is None else {"iterations": iterations}
    kw["salt"] = hub_salt(base)
    card_files, card_ref = {}, None
    if cards is not None:
        root = hub_crypto.derive_key(passphrase, kw["salt"], kw.get("iterations", hub_crypto.ITERATIONS))
        try:
            card_files, card_ref = hub_cards.publish_files(base, cards, root, terms)
        except hub_crypto.SealExhausted as e:
            # a card file matched a scan term every time it was sealed: not
            # chance, plaintext -- never a soft failure
            raise PlaintextLeak(str(e)) from None
        except Exception as e:                       # noqa: BLE001 -- the cards fail softly
            raise CardFilesError(f"{type(e).__name__}: {e}") from None
    inner_obj = {"page": page, "issues": {f: e["key_b64"] for f, e in by_file.items()}}
    if card_ref is not None:
        inner_obj["cards"] = card_ref
    inner = json.dumps(inner_obj, separators=(",", ":")).encode("utf-8")
    for attempt in range(1, MAX_RESEAL + 1):
        bundle = hub_crypto.make_bundle(passphrase, inner, **kw)
        shell = hub_page.shell_html(hub_crypto.bundle_json(bundle)).encode("utf-8")
        if not hits(shell, terms):
            break
    else:
        raise PlaintextLeak(f"the decrypt shell still matched a scan term after {MAX_RESEAL} fresh "
                            "encryptions: that is not chance; the shell itself carries plaintext")
    out = Path(out_dir) if out_dir is not None else publish_dir(base)
    expected = {"index.html"} | {f"issues/{f}" for f in by_file} | set(card_files)
    if out.exists():
        stray = sorted(str(p.relative_to(out)).replace("\\", "/") for p in out.rglob("*")
                       if p.is_file() and str(p.relative_to(out)).replace("\\", "/") not in expected)
        if stray:
            raise PublishError(f"{PUBLISH_RELDIR} holds files the build does not write: {stray}. "
                               "Nothing but the shell and the encrypted issues may be published")
    _write_if_changed(out / "index.html", shell)
    for f, e in by_file.items():
        _write_if_changed(out / "issues" / f, (hub_archive.archive_dir(base) / f).read_bytes())
    for f, b in card_files.items():
        _write_if_changed(out / f, b)
    scan = scan_dir(out, terms)
    if scan["hits"]:
        raise PlaintextLeak(f"plaintext in {out}: {scan['hits']}")
    sizes = {f: (out / f).stat().st_size for f in scan["files"]}
    return {"dir": str(PUBLISH_RELDIR) if out_dir is None else str(out), "files": scan["files"], "sizes": sizes,
            "reseals": attempt - 1, "terms": len(terms), "bundle_salt": bundle["salt"],
            "iterations": bundle["iter"], "cards": card_ref, "card_files": sorted(card_files)}


CONTENT_DIRS = ("cards", "photos", "parts", "fonts")
FONT_LICENCE = "OFL.txt"          # HUB-C: fonts/OFL.txt, the fonts' licence (hub_v2.fonts.LICENCE_PATH)


def clear_superseded(out: Path, dirs=CONTENT_DIRS) -> List[str]:
    """Before a build into a publish directory that persists (Nick's desk):
    remove the card and headshot files an EARLIER build wrote -- each named by
    the hash of its own bytes. Anything else there (a name that is not its
    bytes' hash, a file in another folder) stays, and the build refuses it as
    a stray. The cloud's directory starts empty every run. 5a: parts/ too,
    the new hub's lazy parts (hub.version "v2"), so a desk build switched back
    to v1 clears them instead of refusing them as strays; the current hub
    never writes parts/. HUB-C: fonts/ too -- the new hub's font files
    (<sha16>.woff2, named by their bytes the same way) and fonts/OFL.txt,
    their licence, which the v2 build writes again."""
    import hashlib
    removed = []
    for d in dirs:
        for p in sorted((Path(out) / d).glob("*")) if (Path(out) / d).is_dir() else []:
            if not p.is_file():
                continue
            named = p.suffix in (".enc", ".woff2") and p.name == hashlib.sha256(p.read_bytes()).hexdigest()[:16] + p.suffix
            if named or (d == "fonts" and p.name == FONT_LICENCE):
                p.unlink()
                removed.append(f"{d}/{p.name}")
    return removed
