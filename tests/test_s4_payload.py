"""S4 job 4 (12-01): the payload back under its headroom guard. Three keys
whose screens are lazy (last week's matchup pages, next week's previews, the
team pages' roster columns) ride in the side file (hub_v2.data.SIDE_KEYS);
the page's builder gets them back (attach_players), so the published hub is
byte-identical; store_v2 still keeps last week's Summary views (by kind).
Synthetic (the made-up league); the real size is test_hub_switch's real test."""
import copy
import json
from pathlib import Path

import pytest

import league_state                                    # noqa: F401
from test_hub_v2 import synth_payload, GEN, PASS, TERMS, _archive

from modules.hub_v2 import data as v2data, publish as v2pub, view

NEW = (("last", "cards"), ("next_week", "cards"), ("roster_cols", "cols"))


def _files(d: Path) -> dict:
    return {str(f.relative_to(d)): f.read_bytes() for f in sorted(d.rglob("*")) if f.is_file()}


def _fixed_iv(monkeypatch):
    from types import SimpleNamespace
    from modules import hub_crypto
    monkeypatch.setattr(hub_crypto, "secrets", SimpleNamespace(token_bytes=lambda n: b"\x07" * n))


def test_the_three_lazy_keys_ride_in_the_side_file():
    assert all(k in v2data.SIDE_KEYS for k in NEW)
    p = synth_payload()
    p["engine"] = {"key": "abc"}
    want = {f"{a}.{b}": copy.deepcopy(p["v2"][a][b]) for a, b in NEW}
    obj = v2data.players_file(p)
    for a, b in NEW:
        assert b not in p["v2"][a]                       # the part exists: in the side file, not the payload
        assert obj["moved"][f"{a}.{b}"] == want[f"{a}.{b}"]
    assert p["v2"]["last"]["title"] and "label" in p["v2"]["next_week"] and "keys" in p["v2"]["roster_cols"]
    v2data.attach_players(p, obj)
    assert {f"{a}.{b}": p["v2"][a][b] for a, b in NEW} == want


def test_no_last_week_or_next_week_is_not_an_error():
    p = synth_payload()
    p["engine"] = {"key": "abc"}
    p["v2"]["last"] = None                               # week 1
    p["v2"]["next_week"] = None                          # after the season's last week
    obj = v2data.players_file(p)
    assert "last.cards" not in obj["moved"] and "next_week.cards" not in obj["moved"]
    v2data.attach_players(p, obj)
    assert p["v2"]["last"] is None and p["v2"]["next_week"] is None


def test_a_side_file_without_last_weeks_cards_is_refused():
    p = synth_payload()
    p["engine"] = {"key": "abc"}
    obj = v2data.players_file(p)
    obj["moved"].pop("last.cards")
    with pytest.raises(v2data.V2Error, match="last.cards"):
        v2data.attach_players(p, obj)


def test_store_v2_keeps_last_weeks_summary_views_with_its_cards_in_the_side_file():
    p = synth_payload()
    p["engine"] = {"key": "abc"}
    last_sums = {c["views"]["sum"] for c in p["v2"]["last"]["cards"]}
    assert last_sums
    p["matchup_views"].append({"id": "v-mu8-0-win", "kind": "chart", "chart": {"x": [1]}})   # never read by v2
    before = {v["id"] for v in p["matchup_views"] if v["kind"] == "summary"}
    v2data.players_file(p)
    v2data.store_v2(p)
    kept = {v["id"] for v in p["matchup_views"]}
    assert kept == before and last_sums <= kept and "v-mu8-0-win" not in kept


def test_the_page_renders_unchanged_and_the_lazy_screens_carry_them(tmp_path, monkeypatch):
    """The nightly's path (players_file, store_v2, then build_hub's
    attach_players) against the same payload with only the keys moved before
    S4: the view model and every published file byte-identical; last week's
    matchup pages and next week's previews are lazy screens, as before."""
    _fixed_iv(monkeypatch)
    e = _archive(tmp_path)

    def nightly_path(side_keys):
        monkeypatch.setattr(v2data, "SIDE_KEYS", side_keys)
        p = synth_payload()
        p["v2"]["issue"]["file"] = e["enc"]
        p["engine"] = {"key": "abc"}
        obj = json.loads(json.dumps(v2data.players_file(p)))
        v2data.store_v2(p)
        stored = json.loads(json.dumps(p))
        return v2data.attach_players(stored, obj), obj

    old = tuple(k for k in v2data.SIDE_KEYS if k not in NEW)
    new_keys = v2data.SIDE_KEYS
    a, obj_a = nightly_path(old)
    b, obj_b = nightly_path(new_keys)
    assert set(obj_b["moved"]) - set(obj_a["moved"]) == {f"{x}.{y}" for x, y in NEW}
    a["v2"]["players_file"].pop("moved")
    b["v2"]["players_file"].pop("moved")
    assert a == b                                        # the page's input, whole
    vm_a = view.build(a, mode="publish", now=GEN)
    vm_b = view.build(b, mode="publish", now=GEN)
    assert vm_a == vm_b
    lazy = v2pub.lazy_routes(vm_b)
    assert {c["route"] for c in vm_b["last"]["cards"]} <= lazy
    assert {c["route"] for c in vm_b["next_week"]["cards"]} <= lazy
    for x, d in ((a, "a"), (b, "b")):
        v2pub.build(tmp_path, x, PASS, salt=b"\x01" * 16, out_dir=tmp_path / d, iterations=1000, terms=TERMS,
                    now=GEN)
    assert _files(tmp_path / "a") == _files(tmp_path / "b")
