"""
gm_issue.py -- "Price:" and "Scout:" from the phone, through GitHub issues
(claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.3; Nick 11-29: the phone
reaches the engine through issues in newsletter-state, like the entries).

    is_ask(title) -> bool                 a Price: or Scout: title (never an entry)
    parse_ask(title, managers) -> dict    {"kind": "price", "request"} | {"kind": "scout", "manager"}
    answer(base, title, now=None) -> dict {"verdict": "answered" | "refused" | "error", "comment"}

THE TITLES (the prefix in any case; nothing else on the line):

    Price: Nick: +Immanuel Quickley -Pascal Siakam      gm_price's grammar after "Price:"
    Price: Nick: +Okongwu -Garland; +Quickley -Siakam
    Scout: Hayden                                        one manager

A question is not an entry: it changes no state. scripts/apply_entry.py skips
these titles (its queue never applies them, so the catch-up never labels one
"entry-refused"), and deploy/state-repo/.github/workflows/ask.yml answers
them: it restores the state read-only, runs scripts/ask.py, comments the text
summary with the JSON in a collapsed block, and closes the issue -- or, on a
refusal, comments the reason and leaves it open (an edit re-asks).

This module only reads the title; the answers are gm_price's and gm_scout's.

GP1 (12-03, claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md): the GM chat's pricings take the same path
without an issue. The chat's Worker starts ask.yml by workflow_dispatch with ONLY a job id; the runner
fetches the job (fetch_job: the manager and the moves, with the upload token), prices it (price_job: the
same gm_price.price_live as a Price: issue, the manager the JOB's, never the text's) and posts the result
(post_result). Nothing the moves say is ever printed (scripts/ask.py gm-price).

    job_text(manager, moves, managers) -> str     "<manager>: <steps>" (another manager's prefix refused)
    price_job(base, manager, moves) -> dict       {"verdict": "answered" | "refused" | "error", "summary", "result", "run"}
    fetch_job(url, token, job) / post_result(url, token, job, res)

G2 (12-08, claude/HANDOFF_G2_TRADE_PRICING_2026-12-08.md): a job of kind "trade" carries a trade in gm_trade's
grammar (`Nick trade Benton: gives ...; gets ...`) in its "moves". price_trade_job prices it the same way
(gm_trade.price_live, seen by the JOB's manager: a trade not involving him is refused) and returns the same shape.

    price_trade_job(base, manager, text) -> dict  {"verdict", "summary", "result", "run"}

T2 (12-10, claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_2026-12-10.md): a job of kind "trade_check" is a trade
offer's Accept: the Worker sends the offer's trade text and the ACCEPTING manager (the session's). check_trade_job
runs gm_trade.check_live (every rule on today's files; nothing priced, nothing written): "answered" means the trade
still passes (the offer becomes Accepted), "refused" carries the rule's words (the offer stays open).

    check_trade_job(base, manager, text) -> dict  {"verdict", "summary", "result", "run"}
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ASK_RE = re.compile(r"^\s*(?P<kind>price|scout)\s*:\s*(?P<rest>.*?)\s*$", re.I | re.S)
FORMS = ("Price: Nick: +<add> -<drop>  (any gm_price request after \"Price:\")",
         "Scout: <Manager>")
MAX_COMMENT = 60000          # GitHub's comment limit is 65,536 characters
JOB_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")          # GP1: the Worker's job id (16 random bytes, base64url)
HEAD_RE = re.compile(r"^\s*(?P<mgr>[A-Za-z][A-Za-z .'-]*?)\s*:\s*(?P<rest>.*)$", re.S)   # gm_price.HEAD_RE
RUN_RE = re.compile(r"^(?P<at>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?[+-]\d\d:\d\d)-(?P<kind>[a-z][a-z-]*)$")
RESULT_CHARS = 300_000       # the Worker takes 400,000 bytes a result


class AskRefused(ValueError):
    """Not a question the tools can answer; the message says why."""


def forms_text() -> str:
    from . import gm_price
    return ("Accepted titles:\n" + "\n".join(f"- `{f}`" for f in FORMS) + "\n\nA price request:\n"
            + "\n".join(f"- `Price: {f}`" for f in gm_price.FORMS))


def is_ask(title) -> bool:
    return isinstance(title, str) and ASK_RE.match(title) is not None


def parse_ask(title: str, managers) -> dict:
    from . import gm_price
    m = ASK_RE.match(title or "")
    if not m:
        raise AskRefused(f"{title!r} is not a question (Price: or Scout:).\n\n{forms_text()}")
    rest = m["rest"]
    if "\n" in rest.strip():
        raise AskRefused(f"One question per issue, on one line.\n\n{forms_text()}")
    if m["kind"].lower() == "price":
        try:
            return {"kind": "price", "request": gm_price.parse(rest, managers)}
        except gm_price.PriceRefused as e:
            raise AskRefused(str(e)) from None
    hit = [x for x in managers if x.casefold() == rest.strip().casefold()]
    if not hit:
        raise AskRefused(f"Scout: {rest.strip()!r} is not a manager ({', '.join(managers)}).\n\n{forms_text()}")
    return {"kind": "scout", "manager": hit[0]}


def _json_block(obj: dict, budget: int) -> str:
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False, default=str)
    if len(text) > budget:
        return f"(The JSON is {len(text):,} characters, over a comment's room; run the command at the desk for it.)"
    return f"<details><summary>JSON</summary>\n\n```json\n{text}\n```\n</details>"


def slim(obj: dict) -> dict:
    """gm_price.public's JSON without the grid's day rows (the first thing to go when it's too long)."""
    if not isinstance(obj.get("grid"), dict):
        return obj
    return dict(obj, grid={**obj["grid"], "weeks": [{k: v for k, v in w.items() if k != "days"}
                                                    for w in obj["grid"].get("weeks") or []]})


def comment_text(summary: str, obj: dict) -> str:
    """The comment: the summary, then the JSON collapsed. When the JSON does
    not fit, the grid's day rows go first, then the JSON is left out (said)."""
    room = MAX_COMMENT - len(summary) - 200
    block = _json_block(obj, room)
    if block.startswith("(The JSON") and isinstance(obj.get("grid"), dict):
        block = _json_block(slim(obj), room)
    return summary + "\n\n" + block


def answer(base_path, title: str, now: datetime = None) -> dict:
    """The answer to one question title: {"verdict", "comment"}. Never raises
    for a refusal or an engine error (the verdict says which)."""
    from . import gm_context, gm_price, gm_scout, move_ledger
    from .data_loader import MANAGERS
    try:
        q = parse_ask(title, list(MANAGERS))
    except AskRefused as e:
        return {"verdict": "refused", "comment": f"**Not answered** (nothing was priced): {e}\n\nEdit the title "
                                                 "to ask again, or close this issue."}
    try:
        if q["kind"] == "price":
            with move_ledger.without_entry(q["request"].without):   # GM6: "; without entry N" (None: nothing)
                ctx = gm_context.load(base_path, now)
                res = gm_price.price_live(base_path, gm_price.format_request(q["request"]), ctx=ctx)
            return {"verdict": "answered", "comment": comment_text(gm_price.summary_text(res), gm_price.public(res))}
        ctx = gm_context.load(base_path, now)
        res = gm_scout.scout_live(base_path, q["manager"], ctx=ctx)
        return {"verdict": "answered", "comment": comment_text(gm_scout.summary_text(res), res)}
    except gm_price.PriceRefused as e:
        return {"verdict": "refused", "comment": f"**Not priced** (refused): {e}\n\nEdit the title to ask again, "
                                                 "or close this issue."}
    except gm_context.GMError as e:
        return {"verdict": "error", "comment": f"**Not answered**: {e}"}
    except Exception as e:                       # noqa: BLE001 -- answered, never silent
        return {"verdict": "error", "comment": (f"**Not answered**: the engine failed ({type(e).__name__}: {e}). "
                                                "Edit the title to retry, or ask at the desk.")}


# =============================================================================
# GP1: the GM chat's pricings (a job from the Worker, no issue)
# =============================================================================

class JobError(RuntimeError):
    """The Worker couldn't be reached, or refused the job or its result (the status and its words; never
    the moves)."""


def job_text(manager: str, moves: str, managers) -> str:
    """The request a job prices: the JOB's manager (the Worker's session), then the steps. A text with
    another manager's prefix -- at the start or on any step -- is refused; a text with none gets his.
    The parse and every check are gm_price's (in price_job)."""
    if manager not in list(managers):
        raise AskRefused(f"{manager!r} is not a manager ({', '.join(managers)}).")
    t = (moves or "").strip() if isinstance(moves, str) else ""
    if not t:
        raise AskRefused("An empty request.")
    if "\n" in t:
        raise AskRefused("One request, on one line.")
    is_mgr = lambda s: next((x for x in managers if x.casefold() == s.strip().casefold()), None)
    h = HEAD_RE.match(t)
    if h and is_mgr(h["mgr"]):
        if is_mgr(h["mgr"]) != manager:
            raise AskRefused(f"Only {manager}'s own moves are priced here.")
        t = h["rest"].strip()
    for seg in t.split(";"):
        hh = HEAD_RE.match(seg)
        if hh and is_mgr(hh["mgr"]):
            raise AskRefused(f"Only {manager}'s own moves are priced here.")
    return f"{manager}: {t}"


def run_label(run_id) -> str:
    """'the 6:03 AM nightly run on Thu 12-03' from a run id like '2026-12-03T06:03:51.686973-08:00-nightly'
    (the tags' run; the league clock), else None."""
    m = RUN_RE.match(str(run_id or ""))
    if not m:
        return None
    try:
        at = datetime.fromisoformat(m["at"])
    except ValueError:
        return None
    return f"the {at:%I:%M %p} {m['kind']} run on {at:%a %m-%d}".replace("the 0", "the ")


def price_job(base_path, manager: str, moves: str, now: datetime = None, ctx=None, with_grid: bool = True) -> dict:
    """One job's pricing: {"verdict", "summary", "result", "run"}. The same pricing as a Price: issue
    (gm_price.price_live on the restored state), the manager the job's. Never raises: a refusal is
    "refused" with the engine's words; anything else is "error"."""
    from . import gm_context, gm_price, move_ledger
    from .data_loader import MANAGERS
    try:
        text = job_text(manager, moves, list(MANAGERS))
        req = gm_price.parse(text, list(MANAGERS))
    except (AskRefused, gm_price.PriceRefused) as e:
        return {"verdict": "refused", "summary": str(e), "result": None, "run": None}
    try:
        with move_ledger.without_entry(req.without):       # GM6: "; without entry N" (None: nothing)
            if ctx is None:
                ctx = gm_context.load(base_path, now)
            res = gm_price.price_live(base_path, text, ctx=ctx, with_grid=with_grid)
        pub = gm_price.public(res)
        if len(json.dumps(pub, default=str)) > RESULT_CHARS:
            pub = slim(pub)
        return {"verdict": "answered", "summary": gm_price.summary_text(res),
                "result": json.loads(json.dumps(pub, default=str)),
                "run": run_label((res.get("sources") or {}).get("tags_run"))}
    except gm_price.PriceRefused as e:
        return {"verdict": "refused", "summary": str(e), "result": None, "run": None}
    except gm_context.GMError as e:
        return {"verdict": "error", "summary": f"Not answered: {e}"[:2000], "result": None, "run": None}
    except Exception as e:                       # noqa: BLE001 -- answered, never silent
        return {"verdict": "error", "summary": f"the engine failed ({type(e).__name__}: {e})"[:2000],
                "result": None, "run": None}


def price_trade_job(base_path, manager: str, text: str, now: datetime = None, ctx=None, sims: int = None) -> dict:
    """One trade job's pricing (G2): {"verdict", "summary", "result", "run"}, as price_job. The grammar and
    every rule are gm_trade's; the trade is seen by the JOB's manager (gm_trade.seen_by), never the text's
    first name. Refused before anything is loaded when the text doesn't parse. Never raises."""
    from . import gm_context, gm_trade
    from .data_loader import MANAGERS
    if manager not in list(MANAGERS):
        return {"verdict": "refused", "summary": f"{manager!r} is not a manager.", "result": None, "run": None}
    try:
        t = (text or "").strip() if isinstance(text, str) else ""
        req = gm_trade.seen_by(gm_trade.parse(t, list(MANAGERS)), manager)
    except gm_trade.TradeRefused as e:
        return {"verdict": "refused", "summary": str(e), "result": None, "run": None}
    try:
        if ctx is None:
            ctx = gm_context.load(base_path, now)
        res = gm_trade.price_live(base_path, gm_trade.format_request(req), manager=manager, ctx=ctx, sims=sims)
        pub = gm_trade.public(res)
        return {"verdict": "answered", "summary": gm_trade.summary_text(pub),
                "result": json.loads(json.dumps(pub, default=str)),
                "run": run_label((res.get("sources") or {}).get("tags_run"))}
    except gm_trade.TradeRefused as e:
        return {"verdict": "refused", "summary": str(e), "result": None, "run": None}
    except gm_context.GMError as e:
        return {"verdict": "error", "summary": f"Not answered: {e}"[:2000], "result": None, "run": None}
    except Exception as e:                       # noqa: BLE001 -- answered, never silent
        return {"verdict": "error", "summary": f"the engine failed ({type(e).__name__}: {e})"[:2000],
                "result": None, "run": None}


def check_trade_job(base_path, manager: str, text: str, now: datetime = None, ctx=None) -> dict:
    """One trade offer's Accept re-check (T2): {"verdict", "summary", "result", "run"}, as price_trade_job.
    gm_trade.check_live on the restored state, seen by the JOB's manager (the one accepting). "answered": the trade
    passes every rule now; "refused": the rule's words. Never raises."""
    from . import gm_context, gm_trade
    from .data_loader import MANAGERS
    if manager not in list(MANAGERS):
        return {"verdict": "refused", "summary": f"{manager!r} is not a manager.", "result": None, "run": None}
    try:
        t = (text or "").strip() if isinstance(text, str) else ""
        req = gm_trade.seen_by(gm_trade.parse(t, list(MANAGERS)), manager)
    except gm_trade.TradeRefused as e:
        return {"verdict": "refused", "summary": str(e), "result": None, "run": None}
    try:
        if ctx is None:
            ctx = gm_context.load(base_path, now)
        r = gm_trade.check_live(base_path, gm_trade.format_request(req), manager=manager, ctx=ctx)
        run = run_label((r.get("sources") or {}).get("tags_run"))
        day = date_label(r["window"]["day"])
        return {"verdict": "answered",
                "summary": f"The trade still passes every rule{' on ' + run if run else ''}; it takes effect {day}.",
                "result": {"kind": "trade_check", "ok": True, "window": r["window"]}, "run": run}
    except gm_trade.TradeRefused as e:
        return {"verdict": "refused", "summary": str(e), "result": None, "run": None}
    except gm_context.GMError as e:
        return {"verdict": "error", "summary": f"Not answered: {e}"[:2000], "result": None, "run": None}
    except Exception as e:                       # noqa: BLE001 -- answered, never silent
        return {"verdict": "error", "summary": f"the engine failed ({type(e).__name__}: {e})"[:2000],
                "result": None, "run": None}


def date_label(iso: str) -> str:
    """'Mon 12-14' from an ISO day (the cards' form)."""
    from datetime import date as _date
    d = _date.fromisoformat(str(iso)[:10])
    return f"{d:%a} {d:%m-%d}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                   # never follow a redirect with the token


def _call(method: str, url: str, token: str, path: str, body: dict = None, timeout: float = 30.0) -> dict:
    """The Worker, with the upload token: https only, no redirects. RAISES JobError with the status and
    the Worker's own words (which never echo the moves)."""
    from .gm_snapshot import USER_AGENT
    if not url or not token:
        raise JobError("no Worker URL or upload token (GM_WORKER_URL, GM_UPLOAD_TOKEN)")
    if not url.startswith("https://"):
        raise JobError("the Worker URL must start with https:// (the token would go out unencrypted)")
    data = None if body is None else json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
    headers = {"User-Agent": USER_AGENT, "Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url.rstrip("/") + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            said = (json.loads(e.read().decode("utf-8", "replace")) or {}).get("error") or ""
        except Exception:                            # noqa: BLE001 -- the status is enough
            said = ""
        raise JobError(f"the Worker answered {e.code}" + (f": {str(said)[:200]}" if said else "")) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise JobError(f"could not reach the Worker ({type(e).__name__})") from None


JOB_KINDS = ("moves", "trade", "trade_check")          # T2: an offer's Accept re-check


def fetch_job(url: str, token: str, job: str) -> dict:
    """{"id", "manager", "moves", "kind"} for a running job (the Worker marks it running). kind (G2): "moves"
    (GP1's, and any job without one) or "trade"; T2: "trade_check" (an offer's Accept)."""
    if not JOB_RE.match(str(job or "")):
        raise JobError("not a job id")
    j = _call("GET", url, token, f"/price_job/{job}")
    if j.get("id") != job or not isinstance(j.get("manager"), str) or not isinstance(j.get("moves"), str):
        raise JobError("the Worker's job is malformed")
    j["kind"] = j.get("kind") or "moves"
    if j["kind"] not in JOB_KINDS:
        raise JobError("the Worker's job is malformed (kind)")
    return j


def post_result(url: str, token: str, job: str, res: dict) -> dict:
    return _call("POST", url, token, "/price_result", {"job": job, "verdict": res["verdict"], "summary": res["summary"],
                                                       "result": res.get("result"), "run": res.get("run")})
