"""
GP1 (claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md): the GM chat's pricing on
ask.yml's dispatch path. The job's text (the manager the JOB's, never the
text's), the pricing (the same gm_price.price_live as a Price: issue, so its
numbers equal price_request's on the synthetic league), `ask.py gm-price`
(fetch, price, post; it prints no moves), the Worker calls (https only, no
redirects), and the workflow's dispatch path (one input, validated; no moves
in an input, an env value or a line; a token that reads contents only).
Made-up players (tests/advice_goals_fixture.py).
"""

from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import advice_goals_fixture as F                       # noqa: E402
import ask                                               # noqa: E402
from modules import gm_issue as gi                       # noqa: E402
from modules import gm_price as gp                       # noqa: E402
from modules.data_loader import MANAGERS                 # noqa: E402

M = list(MANAGERS)
TIES = {(m, w): 0.5 for m in F.OPP for w in F.OPP[m]}
WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows"
JOB = "AbCdEfGhIjKlMnOpQrStUv"
SECRET_MOVE = "Both Guy"          # a player name that must never reach the log


# =============================================================================
# the job's text
# =============================================================================

def test_job_text_is_the_jobs_manager_never_the_texts():
    assert gi.job_text("Nick", "+Both Guy -Spare", M) == "Nick: +Both Guy -Spare"
    assert gi.job_text("Nick", "nick: +Both Guy -Spare; +Wire 0 -Bench 0", M) == "Nick: +Both Guy -Spare; +Wire 0 -Bench 0"
    for moves, why in [("Hayden: +Both Guy -Spare", "own moves"), ("+A -B; Benton: +C -D", "own moves"),
                       ("", "empty"), (None, "empty"), ("+A\n-B", "one line")]:
        with pytest.raises(gi.AskRefused, match=why):
            gi.job_text("Nick", moves, M)
    with pytest.raises(gi.AskRefused, match="not a manager"):
        gi.job_text("Mallory", "+A -B", M)


def test_run_label():
    assert gi.run_label("2026-12-03T06:03:51.686973-08:00-nightly") == "the 6:03 AM nightly run on Thu 12-03"
    assert gi.run_label("2026-12-03T15:31:02-08:00-afternoon") == "the 3:31 PM afternoon run on Thu 12-03"
    assert gi.run_label(None) is None and gi.run_label("gh-1-1") is None


# =============================================================================
# the pricing: price_live's, with the job's manager
# =============================================================================

@pytest.fixture()
def fixture_live(monkeypatch):
    """gm_price.price_live on the synthetic league: price_request on F.inputs, plus the live keys."""
    fx = F.fixture()
    inp = F.inputs(fx, nick_adds=2)
    calls = []

    def live(base, text, now=None, ctx=None, with_grid=True):
        calls.append(text)
        print(f"engine chatter about {SECRET_MOVE}")              # the engine's own output names players
        print(f"warning: {SECRET_MOVE}", file=sys.stderr)
        res = gp.price_request(inp, gp.parse(text, M), opponents=F.OPP, ties=TIES)
        res["seconds"] = {"context": 0, "pricing": res.pop("pricing_seconds"), "grid": None, "total": 0}
        res["as_of"] = "2026-12-03T07:42:00-08:00"
        res["sources"] = {"tags_run": "2026-12-03T06:03:51.686973-08:00-nightly"}
        return res
    monkeypatch.setattr(gp, "price_live", live)
    from modules import gm_context
    monkeypatch.setattr(gm_context, "load", lambda *a, **k: object())      # price_live (the stand-in) takes the ctx
    return inp, calls


def test_a_job_prices_exactly_what_the_issue_path_prices(fixture_live, tmp_path):
    inp, calls = fixture_live
    r = gi.price_job(tmp_path, "Nick", "+Both Guy -Spare", ctx=object())
    assert r["verdict"] == "answered" and calls == ["Nick: +Both Guy -Spare"]
    direct = gp.price_request(inp, gp.parse("Nick: +Both Guy -Spare", M), opponents=F.OPP, ties=TIES)
    s, d = r["result"]["steps"][0], direct["steps"][0]
    assert s["horizon"]["dwp"] == d["horizon"]["dwp"] and s["odds"] == d["odds"] and s["weeks"] == d["weeks"]
    assert r["result"]["total"]["weeks"] == direct["total"]["weeks"]
    assert not any(k.startswith("_") for k in r["result"])                 # gm_price.public
    assert r["summary"].startswith("**Price:** `Nick: +Both Guy -Spare`")
    assert r["run"] == "the 6:03 AM nightly run on Thu 12-03"
    # the same text the issue path comments (gm_issue.answer) and scripts/price.py prints (only the
    # seconds differ, run to run)
    secs = lambda s: re.sub(r"\n\nSeconds: [^\n]*", "", s).strip()
    issue = gi.answer(tmp_path, "Price: Nick: +Both Guy -Spare")
    assert issue["verdict"] == "answered"
    assert secs(issue["comment"].split("\n\n<details>")[0]) == secs(r["summary"])
    import price
    buf = io.StringIO()
    old, sys.stdout = sys.stdout, buf
    try:
        assert price.main(["Nick: +Both Guy -Spare", "--base-path", str(tmp_path)]) == 0
    finally:
        sys.stdout = old
    assert secs(buf.getvalue().replace(f"engine chatter about {SECRET_MOVE}\n", "")) == secs(r["summary"])


def test_the_manager_comes_from_the_job_only(fixture_live, tmp_path):
    _inp, calls = fixture_live
    r = gi.price_job(tmp_path, "Nick", "Hayden: +Both Guy -Spare", ctx=object())
    assert r["verdict"] == "refused" and "own moves" in r["summary"] and calls == []
    r = gi.price_job(tmp_path, "Nick", "-Spare", ctx=object())            # gm_price's own grammar check
    assert r["verdict"] == "refused" and "every step adds" in r["summary"] and calls == []


def test_an_engine_refusal_and_an_engine_error(monkeypatch, tmp_path):
    def refuse(*a, **k):
        raise gp.PriceRefused("Both Guy is on Hayden's roster.")
    monkeypatch.setattr(gp, "price_live", refuse)
    r = gi.price_job(tmp_path, "Nick", "+Both Guy -Spare", ctx=object())
    assert r == {"verdict": "refused", "summary": "Both Guy is on Hayden's roster.", "result": None, "run": None}

    def boom(*a, **k):
        raise KeyError("x")
    monkeypatch.setattr(gp, "price_live", boom)
    r = gi.price_job(tmp_path, "Nick", "+Both Guy -Spare", ctx=object())
    assert r["verdict"] == "error" and "KeyError" in r["summary"]


# =============================================================================
# ask.py gm-price: fetch, price, post; nothing of the moves in the log
# =============================================================================

def _fake_worker(monkeypatch, job=None, post_error=None):
    seen = {"posted": None, "fetched": 0}

    def fetch(url, token, jid):
        seen["fetched"] += 1
        assert (url, token, jid) == ("https://gm.test", "tok", JOB)
        if job is None:
            raise gi.JobError("the Worker answered 409: the job is failed")
        return job

    def post(url, token, jid, res):
        if post_error:
            raise gi.JobError(post_error)
        seen["posted"] = (jid, res)
        return {"stored": "done"}
    monkeypatch.setattr(gi, "fetch_job", fetch)
    monkeypatch.setattr(gi, "post_result", post)
    monkeypatch.setenv("GM_WORKER_URL", "https://gm.test")
    monkeypatch.setenv("GM_UPLOAD_TOKEN", "tok")
    return seen


def test_gm_price_posts_the_result_and_prints_no_moves(fixture_live, monkeypatch, capsys, tmp_path):
    seen = _fake_worker(monkeypatch, {"id": JOB, "manager": "Nick", "moves": "Nick: +Both Guy -Spare"})
    assert ask.main(["--base-path", str(tmp_path), "gm-price", "--job", JOB]) == 0
    out = capsys.readouterr()
    log = out.out + out.err
    assert SECRET_MOVE not in log and "Spare" not in log and "Nick:" not in log, log
    assert re.fullmatch(rf"gm-price job {JOB}: answered \(fetch \d+\.\d s, pricing \d+\.\d s, post \d+\.\d s\)\n", out.out)
    jid, res = seen["posted"]
    assert jid == JOB and res["verdict"] == "answered" and res["summary"].startswith("**Price:**")


def test_gm_price_refused_and_unreachable_jobs(fixture_live, monkeypatch, capsys, tmp_path):
    seen = _fake_worker(monkeypatch, {"id": JOB, "manager": "Nick", "moves": "Hayden: +Both Guy -Spare"})
    assert ask.main(["--base-path", str(tmp_path), "gm-price", "--job", JOB]) == 0
    assert seen["posted"][1]["verdict"] == "refused"
    assert "Both Guy" not in capsys.readouterr().out
    _fake_worker(monkeypatch, None)
    assert ask.main(["--base-path", str(tmp_path), "gm-price", "--job", JOB]) == 1
    assert "not fetched (the Worker answered 409: the job is failed)" in capsys.readouterr().out
    _fake_worker(monkeypatch, {"id": JOB, "manager": "Nick", "moves": "Nick: +Both Guy -Spare"},
                 post_error="the Worker answered 409: too late")
    assert ask.main(["--base-path", str(tmp_path), "gm-price", "--job", JOB]) == 1
    o = capsys.readouterr().out
    assert "wasn't taken" in o and SECRET_MOVE not in o
    assert ask.main(["gm-price", "--job", "not-a-job; rm -rf /"]) == 2


def test_the_worker_calls_are_https_only_and_name_no_moves(monkeypatch):
    with pytest.raises(gi.JobError, match="https"):
        gi.fetch_job("http://gm.test", "tok", JOB)
    with pytest.raises(gi.JobError, match="no Worker URL"):
        gi.fetch_job("", "tok", JOB)
    with pytest.raises(gi.JobError, match="not a job id"):
        gi.fetch_job("https://gm.test", "tok", "x")
    sent = {}

    class R:
        def __init__(self, body): self.body = body
        def read(self): return json.dumps(self.body).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class Opener:
        def open(self, req, timeout=None):
            sent["url"], sent["method"], sent["headers"] = req.full_url, req.get_method(), dict(req.header_items())
            sent["data"] = req.data
            if req.get_method() == "GET":
                return R({"id": JOB, "manager": "Nick", "moves": "Nick: +A -B"})
            return R({"stored": "done"})
    import urllib.request
    handlers = []
    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: handlers.extend(h) or Opener())
    assert gi.fetch_job("https://gm.test/", "tok", JOB)["manager"] == "Nick"
    assert sent["url"] == f"https://gm.test/price_job/{JOB}" and sent["method"] == "GET" and sent["data"] is None
    assert sent["headers"]["Authorization"] == "Bearer tok"
    assert handlers and all(issubclass(h, urllib.request.HTTPRedirectHandler) for h in handlers)   # no redirects
    gi.post_result("https://gm.test", "tok", JOB, {"verdict": "refused", "summary": "s", "result": None, "run": None})
    assert sent["url"] == "https://gm.test/price_result" and json.loads(sent["data"]) == {
        "job": JOB, "verdict": "refused", "summary": "s", "result": None, "run": None}


# =============================================================================
# ask.yml's dispatch path
# =============================================================================

def test_the_dispatch_path():
    text = (WF / "ask.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    on = wf[True]
    assert set(on["workflow_dispatch"]["inputs"]) == {"job", "kind"}         # the id (GM4: and its kind)
    assert on["workflow_dispatch"]["inputs"]["job"]["required"] is True
    job = wf["jobs"]["price"]
    assert job["if"] == "github.event_name == 'workflow_dispatch' && inputs.kind != 'check'"   # GM4: check is its own job
    assert job["permissions"] == {"contents": "read"}                         # no write to contents, no issues
    steps = job["steps"]
    # the id is checked first, before anything is checked out or run
    first = steps[0]
    assert first["env"] == {"JOB": "${{ inputs.job }}"} and '^[A-Za-z0-9_-]{22}$' in first["run"]
    # the input is only ever an env value, never put in a shell line
    for i, line in enumerate(text.splitlines(), 1):
        if "inputs.job" in line and not line.strip().startswith("#"):
            assert line.strip() == "JOB: ${{ inputs.job }}", (i, line)
    runs = "\n".join(s.get("run", "") for s in steps)
    assert 'python scripts/ask.py gm-price --job "$JOB"' in runs
    assert "python scripts/state_overlay.py in --state-dir ../state" in runs
    assert "state_overlay.py out" not in runs and "git push" not in runs and "git commit" not in runs
    assert "echo \"$JOB" not in runs and "set -x" not in runs
    price = next(s for s in steps if s.get("name") == "Price")
    assert price["env"] == {"JOB": "${{ inputs.job }}", "GM_WORKER_URL": "${{ secrets.GM_WORKER_URL }}",
                            "GM_UPLOAD_TOKEN": "${{ secrets.GM_UPLOAD_TOKEN }}"}
    # secrets only in the Price step
    for s in steps:
        if s is not price:
            assert "secrets." not in yaml.safe_dump(s), s.get("name")
    for s in steps:
        if s.get("uses", "").startswith("actions/checkout"):
            assert s["with"]["persist-credentials"] is False
    assert "concurrency" not in text
    # the issue path never runs on a dispatch, and the dispatch path never on an issue
    assert wf["jobs"]["route"]["if"].startswith("github.event_name == 'issues' && ")
    assert all(wf["jobs"][j]["needs"] == "route" for j in ("refuse", "ask"))


def test_the_router_and_the_job_module_stay_standard_library_at_the_top():
    import ast
    std = set(sys.stdlib_module_names) | {"__future__"}
    tree = ast.parse((ROOT / "modules" / "gm_issue.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Import):
            assert all(a.name.split(".")[0] in std for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] in std, node.module


# =============================================================================
# real state (Nick's list): read-only, and equal to price_live
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_state_a_job_is_read_only_and_equals_price_live():
    if not (ROOT / "output" / "advice_latest.json").is_file():
        pytest.skip("no league state")
    import hash_state
    from modules import advice_v2 as av
    from modules import gm_context
    before = hash_state.record()
    ctx = gm_context.load(ROOT)
    m = "Nick"
    st = ctx.inputs.managers[m]
    if st.adds_left <= 0 or not ctx.inputs.pool:
        pytest.skip("no add left to price")
    prot = av.protected_for(ctx.inputs, m, av.Settings())
    step = av.activation_step(ctx.inputs, m) or {}
    drop = next(n for n in sorted(st.active, key=lambda n: st.keep.get(n, 0.0))
                if n not in prot and n not in (step.get("drops") or []))
    moves = f"+{ctx.inputs.pool[0]} -{drop}"
    r = gi.price_job(ROOT, m, moves, ctx=ctx)
    live = gp.price_live(ROOT, f"{m}: {moves}", ctx=ctx)
    assert r["verdict"] == "answered"
    def strip(x):                                       # the timings differ run to run, nothing else
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k != "seconds"}
        return [strip(v) for v in x] if isinstance(x, list) else x
    assert strip(r["result"]) == json.loads(json.dumps(strip(gp.public(live)), default=str))
    assert hash_state.record() == before
