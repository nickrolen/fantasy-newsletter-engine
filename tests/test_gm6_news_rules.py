"""GM6 s.2: the GM's news search trusts and dates a source by the injury drafter's rules. The Worker can't run Python, so
its port (deploy/gm-worker/src/news.js) and modules/injury_drafts run the SAME cases (the node side: test/gm6.test.js)."""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules import injury_drafts as d                                          # noqa: E402

C = json.loads((ROOT / "deploy" / "gm-worker" / "test" / "gm6_news_cases.json").read_text(encoding="utf-8"))
NOW = datetime.fromisoformat(C["now"]).astimezone(ZoneInfo("America/Los_Angeles"))


def test_the_drafters_trust_is_the_cases():
    for url, want in C["hosts"]:
        assert bool(d.trusted_host(url, C["domains"])) is want, url


def test_the_drafters_dates_are_the_cases():
    for c in C["times"]:
        t = d.source_time(c, NOW)
        want = c["want"] and datetime.fromisoformat(c["want"])
        assert (t is None and want is None) or t == want, (c, t)


def test_the_workers_search_price_is_the_configs():
    cfg = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    p = cfg["newsletter"]["drafting"]["prices_usd_per_mtok"]["claude-sonnet-5-5"]["web_search_per_1000"]
    src = (ROOT / "deploy" / "gm-worker" / "src" / "index.js").read_text(encoding="utf-8")
    assert f"WEB_SEARCH_USD = {p / 1000};" in src
