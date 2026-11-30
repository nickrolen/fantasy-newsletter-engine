#!/usr/bin/env python3
"""
ask.py -- answer Nick's "Price:" and "Scout:" issues (G1;
claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.3). READ-ONLY.

    python scripts/ask.py route  --event $GITHUB_EVENT_PATH     is it a question, and is it Nick's?
    python scripts/ask.py answer --event $GITHUB_EVENT_PATH --out-dir DIR
    python scripts/ask.py check "Price: Nick: +Quickley -Siakam"      (desk: parse only)
    python scripts/ask.py run "Price: Nick: +Quickley -Siakam"        (desk: the comment's text)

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

Nothing here writes state: the answer is gm_price's or gm_scout's, which read only.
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
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
