#!/usr/bin/env python3
"""
auto_newsletter.py -- AN1, the automatic newsletter, stage 1
(claude/HANDOFF_AN1_AUTOMATIC_NEWSLETTER_2026-12-07.md; modules/auto_newsletter.py
says what each step does and why).

    python scripts/auto_newsletter.py guard [--week N] [--retry] [--preview-week N]
                                            [--missed-week] [--state-dir DIR] [--now ISO]
        Does this firing draft? (standard library only: the workflow's guard job)
    python scripts/auto_newsletter.py draft --week N --out-dir DIR [--preview | --missed-week]
        The Monday-night build and the draft (the cloud, after the closing run).
        --preview: a past week, read-only (Nick's first look at the model's
        draft): the week's steps are not rerun, nothing but the usage log is
        written, and the issue is marked not for publishing.
        --missed-week (AN3): issue N, never made on its own Monday: the same run,
        its steps in an as-of folder (DIR/as_of) whose inputs are set back to
        week N+1's window close (modules/missed_week).
    python scripts/auto_newsletter.py command --event EVENT.json --out-dir DIR
        Nick's `approve`, `revise: ...` or `stop` on a "Week N draft ready" issue.
    python scripts/auto_newsletter.py season-log --weeks 1-7 --out-dir DIR [--dry-run --fake-entry FILE]
        AN2: write the season log's entries (config/SEASON_LOG.md) for those
        weeks' published issues, one model call a week, in order (the cloud:
        newsletter.yml's season_log_weeks input). A week in the log is skipped;
        a week with no published issue stops the run. --dry-run: a FAKE API
        answering with FILE's entry, the log written to a copy in DIR.
    python scripts/auto_newsletter.py lines-record --week N
        AN2: print the Betting Lines' record to week N (the prompts' block).
    python scripts/auto_newsletter.py dry-run --week N --out-dir DIR --fake-draft FILE
                                              [--newsletter-config FILE] [--missed-week]
        The whole draft run with a FAKE API that answers with FILE (a real past
        draft, in its three parts): every check runs for real, every file goes to
        DIR, no state is written and nothing is sent anywhere.

Every run writes DIR/plan.json and DIR/post_NN.md: what the workflow posts
(an issue, or comments on Nick's issue) and whether to close it. The key
(ANTHROPIC_NEWSLETTER_KEY) is read from the environment and never printed.

    --newsletter-config FILE   a JSON object of `newsletter` keys merged over the
                               config's (the dry run and Nick's preview before the
                               reviewer adds them to config/league_config.json)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _out(**kv) -> None:
    """Write step outputs for the workflow (and print them)."""
    p = os.environ.get("GITHUB_OUTPUT")
    for k, v in kv.items():
        v = "" if v is None else str(v)
        print(f"{k}={v.splitlines()[0][:200] if v else ''}")
        if p:
            with open(p, "a", encoding="utf-8") as f:
                if "\n" in v:
                    f.write(f"{k}<<AN1_EOF\n{v}\nAN1_EOF\n")
                else:
                    f.write(f"{k}={v}\n")


def cmd_guard(a) -> int:
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "an1_guard", str(Path(a.base_path) / "modules" / "auto_newsletter_guard.py"))
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    try:
        d = g.decide(now, Path(a.base_path), Path(a.state_dir or a.base_path),
                     week=int(a.week) if a.week else None, retry=a.retry,
                     preview_week=int(a.preview_week) if a.preview_week else None,
                     season_log_weeks=a.season_log_weeks or None, missed_week=a.missed_week)
    except Exception as e:   # noqa: BLE001 -- run_guard's GuardError, a missing file: the job fails
        print(f"GUARD REFUSED (newsletter): {type(e).__name__}: {e}")
        return 1
    print(f"newsletter: {'GO' if d['go'] else 'REFUSED' if d['refuse'] else 'nothing to do'} -- "
          f"{d['refuse'] or d['why']}")
    _out(go="true" if d["go"] else "false", week=d["week"] or "", mode=d["mode"], refuse=d["refuse"],
         missed="true" if d.get("missed") else "false")
    return 0


def _config(base: Path, overlay) -> dict:
    cfg = json.loads((base / "config" / "league_config.json").read_text(encoding="utf-8"))
    if overlay:
        extra = json.loads(Path(overlay).read_text(encoding="utf-8"))
        cfg.setdefault("newsletter", {}).update(extra)
    return cfg


def _pipeline(a, base: Path, week: int, mode: str, client, key, claim_check=None, missed=False):
    from modules import auto_newsletter as an
    from modules.league_clock import league_now
    cfg = _config(base, a.newsletter_config)
    opts = an.Options(mode=mode, out_dir=Path(a.out_dir), run_url=a.run_url or "",
                      skip_steps=mode != "draft" and not missed, missed=missed,
                      skip_gates=tuple(getattr(a, "skip_gate", None) or ()))
    return an.Pipeline(base, week, client, cfg, opts, now=league_now, echo=print, key=key,
                       claim_check=claim_check)


def cmd_draft(a) -> int:
    from modules import auto_newsletter as an
    from modules import auto_newsletter_api as api
    base = Path(a.base_path)
    key = None
    try:
        key = api.read_key()
        client = api.Client(key)
    except api.ApiError as e:
        client, err = None, str(e)
    if a.preview and a.missed_week:
        print("--preview or --missed-week, not both")
        return 2
    mode = "preview" if a.preview else "draft"
    if client is None:
        p = _pipeline(a, base, a.week, mode, None, None, missed=a.missed_week)
        p.write_issue_failed({"failed": err})
        print(f"REFUSED: {err}")
        _out(outcome="failed")
        return 1
    p = _pipeline(a, base, a.week, mode, client, key, missed=a.missed_week)
    res = p.run_draft(guard_reason=a.guard_why)
    out = ("skipped" if res.get("skipped") else "failed" if res.get("failed") else
           "published" if res.get("published") else "drafted")
    print(f"week {a.week}: {out}" + (f": {res.get('failed') or res.get('skipped')}"
                                      if out in ("failed", "skipped") else ""))
    _out(outcome=out, week=a.week)
    return 1 if res.get("failed") else 0


def cmd_command(a) -> int:
    from modules import auto_newsletter as an
    from modules import auto_newsletter_api as api
    ev = json.loads(Path(a.event).read_text(encoding="utf-8"))
    issue, comment = ev.get("issue") or {}, ev.get("comment") or {}
    labels = [l.get("name") for l in issue.get("labels") or []]
    m = an.WEEK_TITLE.match(str(issue.get("title") or ""))
    action, instructions = an.parse_command(comment.get("body") or "")
    if an.LABEL not in labels or m is None or issue.get("pull_request") or action is None:
        print("not a command on a draft issue: nothing to do")
        _out(action="", week="")
        return 0
    if not an.authorized((comment.get("user") or {}).get("login"), (ev.get("sender") or {}).get("login")):
        print("a command from someone other than Nick: ignored (invariant 12)")
        _out(action="", week="")
        return 0
    week = int(m.group(1))
    base = Path(a.base_path)
    key, client = None, None
    if action in ("revise", "approve"):
        try:
            key = api.read_key()
            client = api.Client(key)
        except api.ApiError as e:
            if action == "revise" or _config(base, a.newsletter_config)["newsletter"].get("recap") == "api":
                p = _pipeline(a, base, week, "draft", None, None)
                p.write_comment([f"**Not done:** {e}"], close=False)
                _out(action=action, week=week, done="false")
                return 1
    p = _pipeline(a, base, week, "draft", client, key)
    try:
        res = p.command(action, instructions)
    except an.Refused as e:
        p.write_comment([f"**Not done:** {api.redact(str(e), key)}"], close=False)
        _out(action=action, week=week, done="false")
        return 1
    _out(action=action, week=week, done="true" if res.get("done") else "false",
         published="true" if res.get("published") else "false")
    return 0 if res.get("done") or res.get("why") else 1


def cmd_season_log(a) -> int:
    from modules import auto_newsletter as an
    from modules import auto_newsletter_api as api
    from modules.league_clock import league_now
    base = Path(a.base_path)
    key, client = None, None
    if a.dry_run:
        if not a.fake_entry:
            print("--dry-run needs --fake-entry FILE (the fake API's entry)")
            return 2
        entry = Path(a.fake_entry).read_text(encoding="utf-8")

        def answer(req):
            text = req["messages"][-1]["content"][-1]["text"]
            return entry, {"input_tokens": int(len(text) / 3.3), "output_tokens": int(len(entry) / 3.3) + 4000}
        client = api.FakeClient(answer)
    else:
        try:
            key = api.read_key()
            client = api.Client(key)
        except api.ApiError as e:
            print(f"REFUSED: {e}")
    cfg = _config(base, a.newsletter_config)
    opts = an.Options(mode="dry-run" if a.dry_run else "season-log", out_dir=Path(a.out_dir),
                      run_url=a.run_url or "")
    res = an.season_log_run(base, a.weeks, client, cfg, opts, now=league_now, echo=print, key=key)
    out = "failed" if (res["failed"] or res["stopped"]) else "written"
    print(f"season log {a.weeks}: {out}; weeks written {res['written'] or 'none'}; ${res['usd']:.2f}"
          + (f"; {res['failed'] or res['stopped']}" if out == "failed" else ""))
    if a.dry_run:
        (Path(a.out_dir) / "season_log_run.json").write_bytes(
            (json.dumps(res, indent=2, default=str) + "\n").encode("utf-8"))
    _out(outcome=out, weeks=a.weeks)
    return 1 if out == "failed" else 0


def cmd_lines_record(a) -> int:
    from modules import season_log as slog
    base = Path(a.base_path)
    print(slog.record_block(slog.lines_record(base, a.week)))
    return 0


def fake_answer(draft_text: str, dek: str):
    """The dry run's API: Part k = the draft's sections, the editor = the draft
    it was given, a fix round = every sentence unchanged. Usage is MODELLED from
    the request's size (made-up money: the shape of a real bill, not one)."""
    from modules import auto_newsletter as an
    import re
    heads = list(an.SECTION_HEAD.finditer(draft_text))
    at = {int(m.group(1)): m.start() for m in heads}
    parts = {1: draft_text[:at[5]].rstrip().rstrip("-").rstrip() + "\n",
             2: draft_text[at[5]:at[9]].rstrip().rstrip("-").rstrip() + "\n",
             3: draft_text[at[9]:].rstrip() + "\n\n" + (f"**Dek:** {dek}\n" if dek else "")}
    state = {"first": True}

    def tok(s: str) -> int:
        return int(len(s) / 3.3)

    def answer(req: dict):
        msgs = req["messages"]
        docs = sum(len(b["source"]["data"]) for b in msgs[0]["content"] if b.get("type") == "document")
        rest = len(json.dumps(msgs)) - docs + len(json.dumps(req["system"]))
        last = msgs[-1]["content"][-1]["text"]
        if "THE DRAFT:" in last:
            text = last.split("THE DRAFT:\n\n", 1)[1]
        elif "THE FLAGGED SENTENCES:" in last:
            ids = re.findall(r"(?m)^(\d+)\. Line \d+ -- .*\n(.*)$", last)
            text = json.dumps({"replacements": [{"id": int(i), "text": s} for i, s in ids]})
        else:
            n = sum(1 for m in msgs if m["role"] == "user")
            text = parts[n]
        u = {"input_tokens": tok(" " * rest), "output_tokens": tok(text) + 4000,
             "cache_creation_input_tokens": tok(" " * docs) if state["first"] else 0,
             "cache_creation": {"ephemeral_1h_input_tokens": tok(" " * docs) if state["first"] else 0},
             "cache_read_input_tokens": 0 if state["first"] else tok(" " * docs),
             "server_tool_use": {"web_search_requests": 5 if parts[3] == text else 0}}
        state["first"] = False
        return text, u
    return answer


def cmd_dry_run(a) -> int:
    from modules import auto_newsletter_api as api
    base = Path(a.base_path)
    draft = Path(a.fake_draft).read_text(encoding="utf-8")
    dek = None
    if a.fake_dek_from:
        dek = json.loads(Path(a.fake_dek_from).read_text(encoding="utf-8")).get(str(a.week))
    client = api.FakeClient(fake_answer(draft, dek))
    p = _pipeline(a, base, a.week, "dry-run", client, None, missed=a.missed_week)
    res = p.run_draft(guard_reason="(dry run: the window isn't checked)")
    (Path(a.out_dir) / "dry_run.json").write_bytes(
        (json.dumps({k: v for k, v in res.items() if k != "draft"}, indent=2, default=str) + "\n").encode("utf-8"))
    (Path(a.out_dir) / "run.log").write_bytes(("\n".join(p.log) + "\n").encode("utf-8"))
    print(f"dry run week {a.week}: {'FAILED: ' + res['failed'] if res.get('failed') else 'drafted'}; "
          f"{len(client.requests)} fake API calls; files in {a.out_dir}")
    return 1 if res.get("failed") else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AN1: the automatic newsletter, stage 1.")
    ap.add_argument("--base-path", default=str(ROOT), help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("guard")
    g.add_argument("--week")
    g.add_argument("--retry", action="store_true")
    g.add_argument("--preview-week")
    g.add_argument("--state-dir")
    g.add_argument("--now")
    g.add_argument("--season-log-weeks", default=None, help="AN2: the backfill's weeks (1-7, or 8)")
    g.add_argument("--missed-week", action="store_true", help="AN3: --week was never made on its own Monday")
    sl = sub.add_parser("season-log")
    sl.add_argument("--weeks", required=True)
    sl.add_argument("--out-dir", required=True)
    sl.add_argument("--run-url", default="")
    sl.add_argument("--newsletter-config", default=None)
    sl.add_argument("--dry-run", action="store_true")
    sl.add_argument("--fake-entry", default=None)
    lr = sub.add_parser("lines-record")
    lr.add_argument("--week", type=int, required=True)
    for name in ("draft", "command", "dry-run"):
        s = sub.add_parser(name)
        s.add_argument("--out-dir", required=True)
        s.add_argument("--run-url", default="")
        s.add_argument("--newsletter-config", default=None)
        if name != "command":
            s.add_argument("--week", type=int, required=True)
        if name in ("draft", "dry-run"):
            s.add_argument("--missed-week", action="store_true",
                           help="AN3: an issue never made on its own Monday (modules/missed_week)")
        if name == "draft":
            s.add_argument("--preview", action="store_true")
            s.add_argument("--guard-why", default=None)
        if name == "command":
            s.add_argument("--event", required=True)
        if name == "dry-run":
            s.add_argument("--fake-draft", required=True)
            s.add_argument("--fake-dek-from", default=None)
            s.add_argument("--skip-gate", action="append", choices=["integrity", "check_rosters",
                                                                     "check_playerlist"],
                           help="a gate not run in this dry run (integrity runs past the remote "
                                "shell's 3 minutes; run it on its own)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if a.cmd == "guard":
        return cmd_guard(a)
    sys.path.insert(0, str(Path(a.base_path).resolve()))
    return {"draft": cmd_draft, "command": cmd_command, "dry-run": cmd_dry_run, "season-log": cmd_season_log,
            "lines-record": cmd_lines_record}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
