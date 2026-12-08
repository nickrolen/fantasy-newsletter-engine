"""Skips for tests that exist to check the league's REAL state (P2, 10-31).

The league's state lives in the private repo nickrolen/newsletter-state
(config/STATE_MANIFEST.json); the public CI has none of it. A test whose
point is the real data -- the real rulings, the real trade log, the real
PLAYERLIST snapshots, the issues that actually shipped in 2025-26 -- is
skipped where that data is absent, and ONLY such a test: a test that merely
needs a file of the right shape uses a fixture instead. Every use names the
files and says why. On Nick's machine, with the state pulled, they all run.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def needs_state(*rels, why):
    missing = [r for r in rels if not (ROOT / r).exists()]
    return pytest.mark.skipif(
        bool(missing),
        reason=f"league state not in this checkout ({', '.join(missing)}): {why}")


def actuals_last_day(root=ROOT):
    """The last league day data/player_actuals.json holds for any rostered
    player (None: no cache, or nothing cached yet)."""
    import json
    path = Path(root) / "data" / "player_actuals.json"
    if not path.is_file():
        return None
    from datetime import date
    blob = json.loads(path.read_text(encoding="utf-8"))
    ids = {str(i) for i in (blob.get("roster_names") or {}).values()}
    days = [max(r["days"]) for pid, r in (blob.get("players") or {}).items()
            if pid in ids and r.get("days")]
    return date.fromisoformat(max(days)) if days else None


def skip_if_actuals_behind(now=None, root=ROOT):
    """H51 (11-17): a real-state build of the hub or the cards reads every
    rostered player's actuals through the build's "yesterday" (league clock).
    Between midnight Pacific and the next `state.py pull`, the local cache
    ends the day before that: the normal state, not a failure. Skip then,
    naming both days; never fake the date. A cache that does reach yesterday
    and still lacks a player is a real gap, and the test runs (and fails)."""
    from datetime import timedelta
    from modules.league_clock import league_now
    now = now or league_now()
    yesterday = now.date() - timedelta(days=1)
    last = actuals_last_day(root)
    if last is None:
        pytest.skip("league state not in this checkout (data/player_actuals.json): the real "
                    "build reads every rostered player's actuals")
    if last < yesterday:
        pytest.skip(f"data/player_actuals.json ends {last}, before this build's yesterday "
                    f"({yesterday}, league clock): the local cache is a day behind until the "
                    "next `python scripts/state.py pull` (the nightly fetches it after midnight "
                    "Pacific). Pull state and re-run.")
    # the other normal gap: a roster synced here (Monday's Step 4) before the
    # next cloud run fetches the new player's actuals
    import json
    from modules import player_actuals as pa
    blob = pa.load(root)
    rosters = json.loads((Path(root) / "config" / "ROSTERS.json").read_text(encoding="utf-8"))
    new = sorted(n for v in (rosters.get("rosters") or {}).values() for n in v
                 if pa.find_days(blob, n) is None)
    if new:
        pytest.skip(f"config/ROSTERS.json has {', '.join(new)}, not yet in data/player_actuals.json "
                    "(a roster synced here before the next cloud run fetched them). Pull state "
                    "after the next run and re-run.")


# =============================================================================
# HB1 (12-07): one REAL hub build per test process
# =============================================================================
# hub_state.build(ROOT, ...) on today's state took 40-60 s in each of about a
# dozen real tests (EP1 decision 3). real_hub() builds it once per process
# (per xdist worker) and hands out copies. A test that builds under a change
# (a monkeypatch, its own inputs, a spy) still calls hub_state.build itself.

_REAL_HUB = {"builds": 0}


def _keep_files(root):
    """data/keepability/*: {name: (mtime_ns, sha256)}; a hub build must never
    write a keepability snapshot (test_hub's rule, kept on the shared build)."""
    import hashlib
    kdir = Path(root) / "data" / "keepability"
    if not kdir.is_dir():
        return {}
    return {p.name: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(kdir.glob("*"))}


def _fingerprint(obj) -> str:
    import hashlib
    import pickle
    return hashlib.sha256(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)).hexdigest()


def _build_real_hub(root):
    import pickle
    from modules import hub_state, keepability_v3
    from modules.league_clock import league_now
    _REAL_HUB["builds"] += 1
    before = _keep_files(root)

    def no_publish(*a, **k):
        raise AssertionError("the hub build wrote a keepability snapshot")
    orig = keepability_v3.publish_snapshot
    keepability_v3.publish_snapshot = no_publish
    try:
        now = league_now()
        po, ro, ao, co = {}, {}, {}, {}
        p = hub_state.build(root, now=now, allow_engine_mismatch=True, echo=lambda *a, **k: None,
                            players_out=po, ratings_out=ro, awards_out=ao, cards_out=co)
    except BaseException as e:                      # noqa: BLE001 -- kept and raised again to every caller
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        _REAL_HUB["error"] = e
        return
    finally:
        keepability_v3.publish_snapshot = orig
    shared = {"cards": {"data": co.pop("data", None), "keeper_watch": co.pop("keeper_watch", None)},
              "basis": ro["result"].pop("basis", None) if isinstance(ro.get("result"), dict) else None}
    _REAL_HUB["blob"] = pickle.dumps({"payload": p, "players": po, "ratings": ro, "awards": ao,
                                      "cards_error": co.get("error"), "now": now,
                                      "keep_before": before, "keep_after": _keep_files(root)},
                                     protocol=pickle.HIGHEST_PROTOCOL)
    _REAL_HUB["shared"] = shared
    _REAL_HUB["fp"] = {k: _fingerprint(v) for k, v in shared.items()}


def _shared(name):
    """One of the build's shared (never copied) objects, checked unchanged."""
    if _fingerprint(_REAL_HUB["shared"][name]) != _REAL_HUB["fp"][name]:
        raise AssertionError(f"the shared real hub build's {name} was changed by an earlier test: it's "
                             "shared, never copied (league_state.real_hub)")
    return _REAL_HUB["shared"][name]


def real_hub(*, cards: bool = False, root=ROOT) -> dict:
    """The REAL hub build, hub_state.build(ROOT, now=league_now(),
    allow_engine_mismatch=True, every out given) on this checkout's state,
    built ONCE per process (per xdist worker) and handed out as a fresh copy
    on every call (a test may change its copy freely):
        "payload"      the build's return (the side file already cut out)
        "players"      players_out: the side file (output/hub_players.json's object)
        "ratings"      ratings_out;  "awards": awards_out
        "cards_error"  cards_out's "error" (None when the cards annotated)
        "now"          the build's clock
        "keep_before", "keep_after"  data/keepability/* around the build
                       (the build runs with keepability_v3.publish_snapshot refused)
    cards=True adds "cards": {"data", "keeper_watch"}, the build's own (cards_out).
    Those two, and ratings["result"]["basis"], are SHARED, never copied:
    they hold data_loader.PlayerIndex objects, which can't be unpickled, and
    whose deep copy isn't faithful (PlayerIndex re-indexes in __setitem__
    after its state is copied, so its fallback lists come out doubled).
    They're fingerprinted at the build and checked on every hand-out: a test
    that changed one fails the next caller loudly.
    A build that raised raises the same exception again on every call (each
    caller keeps its own skip rules: HubInputError, ActualsError, ...).
    Callers check their own needs (needed files, skip_if_actuals_behind)
    first, as before."""
    import pickle
    if Path(root).resolve() != ROOT:
        raise ValueError(f"real_hub builds this checkout only ({ROOT}), not {root}")
    if "blob" not in _REAL_HUB and "error" not in _REAL_HUB:
        _build_real_hub(root)
    if "error" in _REAL_HUB:
        raise _REAL_HUB["error"]
    out = pickle.loads(_REAL_HUB["blob"])
    if isinstance(out["ratings"].get("result"), dict):
        out["ratings"]["result"]["basis"] = _shared("basis")
    if cards:
        out["cards"] = dict(_shared("cards"))
    return out


def real_hub_builds() -> int:
    """How many times this process has run the shared real build (0 or 1)."""
    return _REAL_HUB["builds"]
