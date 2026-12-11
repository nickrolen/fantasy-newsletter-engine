#!/usr/bin/env python3
"""
ask.py -- answer Nick's "Price:" and "Scout:" issues (G1;
claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.3). READ-ONLY.

    python scripts/ask.py route  --event $GITHUB_EVENT_PATH     is it a question, and is it Nick's?
    python scripts/ask.py answer --event $GITHUB_EVENT_PATH --out-dir DIR
    python scripts/ask.py check "Price: Nick: +Quickley -Siakam"      (desk: parse only)
    python scripts/ask.py run "Price: Nick: +Quickley -Siakam"        (desk: the comment's text)
    python scripts/ask.py gm-price --job <id>      (ask.yml's dispatch path: the GM chat's pricing, GP1)
    python scripts/ask.py gm-check --job <id>      (ask.yml's dispatch path: a GM move's dry run, GM4)

route   writes ask=true|false and nick=true|false to $GITHUB_OUTPUT (ask.yml's
        first job): ask when the title is a question (modules/gm_issue.is_ask)
        and the event is an open or a title edit; nick when the issue's author
        AND the event's sender are Nick (apply_entry.authorized: the one login,
        invariant 12). The runner's own python3, the standard library and this
        repo's modules only: it reads the event file, never the title in a shell.
answer  writes DIR/comment.md and, under the workflow, verdict=answered|refused|
        error and close=true|false to $GITHUB_OUTPUT. An answer closes the issue;
        a refusal or an error leaves it open (an edit asks again). Exits 0 for
        all three: a refused question is not a failed run.

gm-price  GP1 (claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md): the GM chat's pricing. Fetches the job
        from the Worker by its id (env GM_WORKER_URL, GM_UPLOAD_TOKEN), prices it as a Price: issue is
        priced (gm_issue.price_job: the manager the job's) and posts the result back. PRIVACY: it never
        prints the moves, the names or the result -- the engine's own output while pricing is swallowed --
        only the job id, the verdict and the seconds. Exits 1 when the Worker can't be reached or refuses
        the job or the result (the Worker's 5-minute timeout then gives the pricing back).
        T2: a job of kind "trade_check" is a trade offer's Accept: gm_issue.check_trade_job (the trade's
        rules on today's files, nothing priced); the log line says "(trade check)".

gm-check  GM4 (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md): a move a manager asked his GM
        to make, checked BEFORE his Confirm. Fetches the move and the Worker's pending receipts by the
        job id, runs modules/gm_moves.check (the ledger's own checks, the ones the apply runs, in a dry
        run that writes nothing) and posts the result back. The same privacy as gm-price: only the job
        id, the verdict and the seconds are printed. Exits 1 when the Worker can't be reached or refuses
        the job or the result (the Worker's timeout then marks the check failed: "Check again").

Nothing here writes state: the answer is gm_price's, gm_scout's or gm_moves.check's, which read only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

UNAUTHORIZED = "Only Nick's questions are answered."


def _gh_output(**kv) -> None:
    out = os.environ.get("GITHUB_OUTPUT")
    if not out:
        return
    with open(out, "a", encoding="utf-8") as f:
        for k, v in kv.items():
            f.write(f"{k}={str(v).replace(chr(10), ' ')}\n")


def _gm_issue():
    """modules/gm_issue.py loaded as a file, without the modules package (whose
    __init__ needs the requirements): the route job runs on the runner's own
    python3 with a sparse checkout. gm_issue's top level is the standard library."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gm_issue_route", ROOT / "modules" / "gm_issue.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def route(event: dict) -> dict:
    """{"ask": bool, "nick": bool} for an issues event."""
    gm_issue = _gm_issue()
    from apply_entry import authorized
    iss = event.get("issue") or {}
    action = event.get("action")
    title_changed = bool(((event.get("changes") or {}).get("title")))
    ask = gm_issue.is_ask(iss.get("title")) and (action == "opened" or (action == "edited" and title_changed))
    bot = ((iss.get("user") or {}).get("login") or "") == "github-actions[bot]"
    nick = authorized((iss.get("user") or {}).get("login"), (event.get("sender") or {}).get("login"))
    return {"ask": bool(ask and not bot), "nick": bool(nick)}


def cmd_route(a) -> int:
    ev = json.loads(Path(a.event).read_text(encoding="utf-8"))
    r = route(ev)
    _gh_output(ask="true" if r["ask"] else "false", nick="true" if r["nick"] else "false")
    print(f"ask={r['ask']} nick={r['nick']}")
    return 0


def cmd_answer(a) -> int:
    from modules import gm_issue
    ev = json.loads(Path(a.event).read_text(encoding="utf-8"))
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    r = route(ev)
    if not r["ask"]:
        (out / "comment.md").write_text("", encoding="utf-8")
        _gh_output(verdict="skipped", close="false")
        print("not a question: nothing to answer")
        return 0
    if not r["nick"]:
        res = {"verdict": "unauthorized", "comment": UNAUTHORIZED}
    else:
        res = gm_issue.answer(Path(a.base_path), ev["issue"]["title"])
    (out / "comment.md").write_text(res["comment"] + "\n", encoding="utf-8")
    _gh_output(verdict=res["verdict"], close="true" if res["verdict"] == "answered" else "false")
    print(f"issue #{ev['issue'].get('number')}: {res['verdict']}")
    return 0


def cmd_check(a) -> int:
    from modules import gm_issue
    from modules.data_loader import MANAGERS
    try:
        q = gm_issue.parse_ask(a.title, list(MANAGERS))
    except gm_issue.AskRefused as e:
        print(f"REFUSED: {e}")
        return 1
    print(q)
    return 0


def cmd_run(a) -> int:
    from modules import gm_issue
    res = gm_issue.answer(Path(a.base_path), a.title)
    print(res["comment"])
    return 0 if res["verdict"] == "answered" else 1


def cmd_gm_price(a) -> int:
    import contextlib
    import io
    import time
    from modules import gm_issue
    job = a.job
    if not gm_issue.JOB_RE.match(job or ""):
        print("gm-price: not a job id")
        return 2
    url, token = os.environ.get("GM_WORKER_URL", ""), os.environ.get("GM_UPLOAD_TOKEN", "")
    t0 = time.perf_counter()
    try:
        j = gm_issue.fetch_job(url, token, job)
    except gm_issue.JobError as e:
        print(f"gm-price job {job}: not fetched ({e})")
        return 1
    t1 = time.perf_counter()
    sink = io.StringIO()                         # the engine's own output names players: never in the log
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        if j.get("kind") == "trade":             # G2: a trade, both teams priced
            res = gm_issue.price_trade_job(Path(a.base_path), j["manager"], j["moves"])
        elif j.get("kind") == "trade_check":     # T2: a trade offer's Accept (the rules only, nothing priced)
            res = gm_issue.check_trade_job(Path(a.base_path), j["manager"], j["moves"])
        else:
            res = gm_issue.price_job(Path(a.base_path), j["manager"], j["moves"])
    t2 = time.perf_counter()
    try:
        gm_issue.post_result(url, token, job, res)
    except gm_issue.JobError as e:
        print(f"gm-price job {job}: {res['verdict']}, but the result wasn't taken ({e})")
        return 1
    tag = {"trade": " (trade)", "trade_check": " (trade check)"}.get(j.get("kind"), "")
    print(f"gm-price job {job}{tag}: {res['verdict']} (fetch {t1 - t0:.1f} s, pricing {t2 - t1:.1f} s, "
          f"post {time.perf_counter() - t2:.1f} s)")
    return 0


def cmd_gm_check(a) -> int:
    import contextlib
    import io
    import time
    from modules import gm_moves
    from modules.league_clock import league_now
    job = a.job
    if not gm_moves.JOB_RE.match(job or ""):
        print("gm-check: not a job id")
        return 2
    url, token = os.environ.get("GM_WORKER_URL", ""), os.environ.get("GM_UPLOAD_TOKEN", "")
    t0 = time.perf_counter()
    try:
        j = gm_moves.fetch_job(url, token, job)
        if j.get("purpose") != "check":
            raise gm_moves.JobError("not a check job")
    except gm_moves.JobError as e:
        print(f"gm-check job {job}: not fetched ({e})")
        return 1
    t1 = time.perf_counter()
    sink = io.StringIO()                         # the engine's own output names players: never in the log
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        res = gm_moves.check(Path(a.base_path), j["manager"], j["text"], j.get("pending") or [], league_now())
    t2 = time.perf_counter()
    try:
        gm_moves.post_check(url, token, job, res)
    except gm_moves.JobError as e:
        print(f"gm-check job {job}: {res['verdict']}, but the result wasn't taken ({e})")
        return 1
    print(f"gm-check job {job}: {res['verdict']} (fetch {t1 - t0:.1f} s, check {t2 - t1:.1f} s, "
          f"post {time.perf_counter() - t2:.1f} s)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("route")
    p.add_argument("--event", required=True)
    p.set_defaults(fn=cmd_route)
    p = sub.add_parser("answer")
    p.add_argument("--event", required=True)
    p.add_argument("--out-dir", required=True)
    p.set_defaults(fn=cmd_answer)
    p = sub.add_parser("check")
    p.add_argument("title")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("run")
    p.add_argument("title")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("gm-price")
    p.add_argument("--job", required=True)
    p.set_defaults(fn=cmd_gm_price)
    p = sub.add_parser("gm-check")
    p.add_argument("--job", required=True)
    p.set_defaults(fn=cmd_gm_check)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
