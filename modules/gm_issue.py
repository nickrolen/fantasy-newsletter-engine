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
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ASK_RE = re.compile(r"^\s*(?P<kind>price|scout)\s*:\s*(?P<rest>.*?)\s*$", re.I | re.S)
FORMS = ("Price: Nick: +<add> -<drop>  (any gm_price request after \"Price:\")",
         "Scout: <Manager>")
MAX_COMMENT = 60000          # GitHub's comment limit is 65,536 characters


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


def comment_text(summary: str, obj: dict) -> str:
    """The comment: the summary, then the JSON collapsed. When the JSON does
    not fit, the grid's day rows go first, then the JSON is left out (said)."""
    room = MAX_COMMENT - len(summary) - 200
    block = _json_block(obj, room)
    if block.startswith("(The JSON") and isinstance(obj.get("grid"), dict):
        slim = dict(obj, grid={**obj["grid"], "weeks": [{k: v for k, v in w.items() if k != "days"}
                                                          for w in obj["grid"].get("weeks") or []]})
        block = _json_block(slim, room)
    return summary + "\n\n" + block


def answer(base_path, title: str, now: datetime = None) -> dict:
    """The answer to one question title: {"verdict", "comment"}. Never raises
    for a refusal or an engine error (the verdict says which)."""
    from . import gm_context, gm_price, gm_scout
    from .data_loader import MANAGERS
    try:
        q = parse_ask(title, list(MANAGERS))
    except AskRefused as e:
        return {"verdict": "refused", "comment": f"**Not answered** (nothing was priced): {e}\n\nEdit the title "
                                                 "to ask again, or close this issue."}
    try:
        ctx = gm_context.load(base_path, now)
        if q["kind"] == "price":
            res = gm_price.price_live(base_path, gm_price.format_request(q["request"]), ctx=ctx)
            return {"verdict": "answered", "comment": comment_text(gm_price.summary_text(res), gm_price.public(res))}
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
