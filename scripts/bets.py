#!/usr/bin/env python3
"""
bets.py -- BT1's engine side of the bets (modules/bets.py; claude/HANDOFF_BT1_BETS_2026-12-17.md).

    python scripts\\bets.py markets                  the markets the snapshot would carry (counts only)
    python scripts\\bets.py settle --push            the cloud's step: the Worker's matched bets ->
                                                     decided -> posted back -> output/bets_ledger.json
    python scripts\\bets.py settle --from F.json     a local look: decide a saved /bets_ledger answer
                                                     (prints counts; writes nothing)

settle --push reads GM_WORKER_URL and GM_UPLOAD_TOKEN (the cloud run's secrets). With either unset
it says so and exits 0 (bets are optional; a run never fails for them). It decides every matched
bet again on every run (a stat correction re-settles), posts the results to the Worker's
/bets_settle, and writes output/bets_ledger.json (a state file) for the hub. Printed: counts only,
never a bet's terms.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _call(method: str, path: str, url: str, token: str, body=None, timeout: float = 30.0) -> dict:
    from modules.gm_snapshot import USER_AGENT
    if not url.startswith("https://"):
        raise RuntimeError("the Worker URL must start with https:// (the token would go out unencrypted)")
    data = None if body is None else json.dumps(body, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                          "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"the Worker answered {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f"could not reach the Worker: {e}") from None


def decide(worker: dict, base: Path):
    """(results, ledger doc) for a /bets_ledger answer, from this folder's files."""
    from modules import bets, data_loader as dl, price_lock
    from modules.gm_snapshot import run_id
    from modules.league_clock import league_now
    r = bets.rules()
    records = dl.load_records(base / "config" / "RECORDS.json")
    fin = bets.finals(records)
    managers = list(dl.MANAGERS)
    worker = bets.this_season(worker, dl.CURRENT_SEASON)          # last season's bets are never decided again
    rows = worker.get("bets") or []
    winners = {"title": None, "playoff": None, "cup": None}
    if any(b.get("market", {}).get("k") == "s" for b in rows):
        schedule = dl.load_schedule(base / "config" / "SCHEDULE.json")
        winners = bets.season_winners(dl.CURRENT_SEASON, records, schedule, managers)
    results = bets.settle_all(rows, fin, winners, r, first_tip_of=lambda d: price_lock.first_tip(d))
    doc = bets.ledger_doc(worker, results, managers, league_now(), run_id(base))
    return results, doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="BT1: the bets' markets and settling.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("markets", help="the markets the snapshot would carry (counts only)")
    s = sub.add_parser("settle", help="decide the Worker's matched bets")
    s.add_argument("--push", action="store_true", help="GET /bets_ledger, POST /bets_settle, write the ledger file")
    s.add_argument("--from", dest="src", default=None, help="a saved /bets_ledger answer (a local look; writes nothing)")
    ap.add_argument("--base-path", default=str(ROOT))
    a = ap.parse_args(argv)
    base = Path(a.base_path)
    from modules import bets
    if a.cmd == "markets":
        from modules import gm_context
        p = bets.markets_part(gm_context.load(base))
        print(f"bets markets: week {p['line']['week']}, {len(p['matchups'])} matchups "
              f"({sum(m['open'] for m in p['matchups'])} offered), "
              f"{sum(sum(x['open'] for x in m['sides']) for m in p['season'])} season sides offered, "
              f"first tip {'set' if p['first_tip'] else 'none today'}, cap ${p['cap_dollars']}")
        return 0
    if a.src:
        worker = json.loads(Path(a.src).read_text(encoding="utf-8"))
        results, doc = decide(worker, base)
        print(f"bets settle (local look): {len(worker.get('bets') or [])} bets, {len(results)} decided, nothing written")
        return 0
    url, token = os.environ.get("GM_WORKER_URL", ""), os.environ.get("GM_UPLOAD_TOKEN", "")
    if not a.push:
        ap.error("settle needs --push or --from")
    if not (url and token):
        print("bets: not settled (GM_WORKER_URL or GM_UPLOAD_TOKEN is not set: the GM chat isn't set up)")
        return 0
    try:
        worker = _call("GET", "/bets_ledger", url, token)
        results, doc = decide(worker, base)
        if results:
            ans = _call("POST", "/bets_settle", url, token, {"results": results})
            print(f"bets settle: {len(results)} decided; the Worker changed {int(ans.get('changed') or 0)}")
        doc_after = _call("GET", "/bets_ledger", url, token)
        _results, doc = decide(doc_after, base)
        bets.write_ledger(base, doc)
    except Exception as e:                           # noqa: BLE001 -- soft: the run goes on
        print(f"bets: NOT SETTLED: {type(e).__name__}: {str(e)[:300]}")
        return 1
    n = len(doc["bets"])
    print(f"bets: ledger written ({n} league-visible bet{'s' if n != 1 else ''}, {doc['open_public']} open to anyone)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
