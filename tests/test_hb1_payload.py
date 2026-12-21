"""HB1 (12-07): the payload back under its headroom guard again. This week's
matchup cards (v2.matchups: the win-chance chart gains a point a pricing run,
~7 a day) ride in the side file (hub_v2.data.SIDE_V2_KEYS, by their bare
name); the page's builder gets them back (attach_players), so the published
hub is byte-identical; store_v2 still keeps this week's Summary views (by
kind, S4). Synthetic (the made-up league); the real size is
test_hub_switch's real test."""
import copy
import html as _html
import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

import league_state                                    # noqa: F401
from test_hub_v2 import synth_payload, GEN, PASS, TERMS, _archive

from modules.hub_v2 import data as v2data, publish as v2pub, view, page

ROOT = Path(__file__).resolve().parents[1]


def _files(d: Path) -> dict:
    return {str(f.relative_to(d)): f.read_bytes() for f in sorted(d.rglob("*")) if f.is_file()}


def _fixed_iv(monkeypatch):
    from types import SimpleNamespace
    from modules import hub_crypto
    monkeypatch.setattr(hub_crypto, "secrets", SimpleNamespace(token_bytes=lambda n: b"\x07" * n))


def _visible_text(h: str) -> str:
    h = re.sub(r"<(script|style)\b.*?</\1>", " ", h, flags=re.S | re.I)
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def _synth():
    p = synth_payload()
    p["engine"] = {"key": "abc"}
    return p


def test_this_weeks_matchups_ride_in_the_side_file_and_come_back():
    assert v2data.SIDE_V2_KEYS == ("matchups",)
    assert not any("." in k for k in v2data.SIDE_V2_KEYS)          # bare names: never mistaken for blk.key
    p = _synth()
    want = copy.deepcopy(p["v2"]["matchups"])
    assert want
    obj = v2data.players_file(p)
    assert "matchups" not in p["v2"]                               # the part exists: in the side file only
    assert obj["moved"]["matchups"] == want
    assert "matchups" in p["v2"]["players_file"]["moved"]
    assert p["matchups"]["cards"]                                  # the top-level cards stay (the v1 keys, hub_cards)
    v2data.attach_players(p, obj)
    assert p["v2"]["matchups"] == want


def test_no_matchups_is_not_an_error():
    p = _synth()
    del p["v2"]["matchups"]
    obj = v2data.players_file(p)
    assert "matchups" not in obj["moved"] and "matchups" not in p["v2"]["players_file"]["moved"]
    v2data.attach_players(p, obj)
    assert "matchups" not in p["v2"]


def test_a_side_file_without_the_matchups_is_refused():
    p = _synth()
    obj = v2data.players_file(p)
    obj["moved"].pop("matchups")
    with pytest.raises(v2data.V2Error, match="lacks matchups"):
        v2data.attach_players(p, obj)


def test_an_unknown_bare_name_and_a_doubled_key_are_refused():
    p = _synth()
    obj = v2data.players_file(p)
    p["v2"]["players_file"]["moved"].append("nonsense")
    obj["moved"]["nonsense"] = []
    with pytest.raises(v2data.V2Error, match="nonsense"):
        v2data.attach_players(p, obj)
    q = _synth()
    o2 = v2data.players_file(q)
    q["v2"]["matchups"] = []                                       # both copies: never pick one
    with pytest.raises(v2data.V2Error, match="carries v2.matchups"):
        v2data.attach_players(q, o2)


def test_store_v2_keeps_this_weeks_summary_views_with_the_matchups_in_the_side_file():
    p = _synth()
    this_sums = {mv["views"]["sum"] for mv in p["v2"]["matchups"]}
    assert this_sums
    p["matchup_views"].append({"id": "v-mu8-0-win", "kind": "chart", "chart": {"x": [1]}})   # never read by v2
    ref = copy.deepcopy(p)
    v2data.store_v2(ref)                                           # the rule with the matchups in the payload
    v2data.players_file(p)
    v2data.store_v2(p)
    kept = [v["id"] for v in p["matchup_views"]]
    assert kept == [v["id"] for v in ref["matchup_views"]]
    assert this_sums <= set(kept) and "v-mu8-0-win" not in kept


def test_the_page_renders_unchanged(tmp_path, monkeypatch):
    """The nightly's path (players_file, store_v2, then build_hub's
    attach_players) with and without v2.matchups in the side file: the same
    page input, view model and visible text, and every published file byte
    for byte."""
    _fixed_iv(monkeypatch)
    e = _archive(tmp_path)

    def nightly_path(v2_keys):
        monkeypatch.setattr(v2data, "SIDE_V2_KEYS", v2_keys)
        p = _synth()
        p["v2"]["issue"]["file"] = e["enc"]
        obj = json.loads(json.dumps(v2data.players_file(p)))
        v2data.store_v2(p)
        stored = json.loads(json.dumps(p))
        return v2data.attach_players(stored, obj), obj, len(json.dumps(p))

    a, obj_a, size_a = nightly_path(())
    b, obj_b, size_b = nightly_path(("matchups",))
    assert set(obj_b["moved"]) - set(obj_a["moved"]) == {"matchups"}
    assert size_b < size_a                                         # the stored payload is smaller
    a["v2"]["players_file"].pop("moved")
    b["v2"]["players_file"].pop("moved")
    assert a == b                                                  # the page's input, whole
    vm_a = view.build(copy.deepcopy(a), mode="publish", now=GEN)
    vm_b = view.build(copy.deepcopy(b), mode="publish", now=GEN)
    assert vm_a == vm_b
    now = GEN + timedelta(minutes=5)
    ta = _visible_text(page.render(view.build(copy.deepcopy(a), mode="preview", now=now)))
    tb = _visible_text(page.render(view.build(copy.deepcopy(b), mode="preview", now=now)))
    assert ta and ta == tb                                         # the before/after diff of the visible text: empty
    for x, d in ((a, "a"), (b, "b")):
        v2pub.build(tmp_path, x, PASS, salt=b"\x01" * 16, out_dir=tmp_path / d, iterations=1000, terms=TERMS,
                    now=GEN)
    assert _files(tmp_path / "a") == _files(tmp_path / "b")


def test_every_reader_of_v2_matchups_reads_it_before_the_cut_or_after_attach():
    """The readers (HB1 grep, 12-07): data.py's box stages (box_soft, vsp_soft,
    preview_soft: inside hub_state.build, before players_file cuts the side
    file), store_v2 (by kind, above) and view.build (after attach_players).
    A new reader of the stored payload's v2.matchups must attach first; this
    pin names the files so a new one is looked at."""
    pat = re.compile(r'v2"?\]?\s*(\[\s*"matchups"\s*\]|\.get\(\s*"matchups")')
    import shared_build                                  # EP1: the sources read once per process
    hits = {}
    for rel, text in shared_build.source_texts(ROOT).items():
        n = len(pat.findall(text))
        if n:
            hits[rel] = n
    # HD1: week_ahead.attach (data.sched_soft calls it: inside hub_state.build, before the cut)
    assert hits == {"modules/hub_v2/data.py": 4, "modules/hub_v2/view.py": 1, "modules/hub_v2/week_ahead.py": 1}, hits
    src = (ROOT / "modules" / "hub_state.py").read_text(encoding="utf-8")
    assert src.index("v2data.sched_soft(") < src.index("obj = v2data.players_file(payload)")
    assert src.index("v2data.box_soft(") < src.index("obj = v2data.players_file(payload)")
