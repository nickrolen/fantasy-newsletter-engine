"""
auto_newsletter_api.py -- AN1's Anthropic client: the drafting model's calls,
their cost, the monthly cap and the usage log
(claude/HANDOFF_AN1_AUTOMATIC_NEWSLETTER_2026-12-07.md s.2-3).

THE CONFIG (config/league_config.json -> newsletter; every key required, none
defaulted: a missing or malformed key raises NewsletterConfigError):
    newsletter.publish                    "approve" (stage 1) or "auto" (stage 2)
    newsletter.recap                      "api" (the model writes LAST_WEEK_RECAP.md
                                          on approve) or "nick" (Step 10a stays his)
    newsletter.drafting.model             "claude-fable-5-2" (Nick, 12-07)
    newsletter.drafting.effort            output_config.effort, one of EFFORTS
    newsletter.drafting.monthly_cap_usd   50 (Nick, 12-07)
    newsletter.drafting.max_tokens        {draft, editor, fix, revise, recap,
                                          season_log}: each call's max_tokens
                                          (thinking + text); season_log is AN2's
                                          entry (modules/season_log)
    newsletter.drafting.web_search_max_uses   Section 9's searches, per turn
    newsletter.drafting.prices_usd_per_mtok   {<model>: {input, cache_write_5m,
                                          cache_write_1h, cache_read, output,
                                          web_search_per_1000}}: the price list the
                                          cost is computed from (a model with no
                                          prices raises before any call)

THE KEY. ANTHROPIC_NEWSLETTER_KEY, from the environment only (a secret in
newsletter-state). It is read in one place (Client.__init__), sent only in the
request's x-api-key header, and never printed, logged, written or put in an
exception: every message this module raises or prints goes through redact(),
and an API error is reported by its status and error type, never its body.

THE MONEY. Every call's usage is appended to data/newsletter_usage.jsonl (league
state) with its tokens, searches, the prices used and the dollars. Before each
call: refuse (CapRefused) if this month's total (league clock, calendar month)
plus the call's worst case would pass monthly_cap_usd. The worst case is
deliberately pessimistic: every input token at the dearest input rate (a 1-hour
cache write), plus SEARCH_INPUT_TOKENS of results per allowed search, plus
max_tokens of output, plus every allowed search.

THE TRANSPORT. The standard library only (urllib; no SDK, no new requirement),
streaming (a call at high effort can run for minutes: a silent connection that
long can be dropped). Every content block is kept whole -- thinking with its
signature, server_tool_use, web_search_tool_result with its encrypted content,
text with its citations -- so an assistant turn goes back to the API exactly as
it came, as the GM Worker does (deploy/gm-worker/src/index.js readRound).
"""

from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

API_URL = "https://api.anthropic.com/v1/messages"
# the version the GM Worker sends (deploy/gm-worker/src/index.js callAnthropic): the same
# account, the same request shape (adaptive thinking, output_config.effort, cache_control)
API_VERSION = "2023-06-01"
KEY_ENV = "ANTHROPIC_NEWSLETTER_KEY"
USAGE_REL = Path("data") / "newsletter_usage.jsonl"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MAX_TOKEN_CALLS = ("draft", "editor", "fix", "revise", "recap", "season_log")   # season_log: AN2
PRICE_KEYS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output",
              "web_search_per_1000")
# the worst case's guess at one search's results, as input tokens (a search
# result page is a few thousand tokens; ten results, generously)
SEARCH_INPUT_TOKENS = 15_000
# the worst case's characters per token: the newer tokenizer gives about 3.3 for
# English prose; 2.5 overcounts on purpose
CHARS_PER_TOKEN = 2.5
PAUSE_TURN_LIMIT = 5            # pause_turn continuations of one turn
RETRY_STATUSES = (429, 500, 502, 503, 504, 529)
RETRIES = 3                     # before any byte of the answer arrived
TIMEOUT_S = 900                 # one silent socket read


class NewsletterConfigError(ValueError):
    """A newsletter key is missing or malformed (never defaulted)."""


class CapRefused(RuntimeError):
    """The call would pass the month's cap."""


class ApiError(RuntimeError):
    """The API refused, or the stream broke (status and type, never the body).
    usage: what a stream that broke part way had already cost (None otherwise)."""
    usage = None


# a connection that times out, resets or ends early (urllib.error.URLError is an OSError too)
NETWORK_ERRORS = (OSError, http.client.HTTPException)


# =============================================================================
# the config
# =============================================================================

def _need(d, key, where):
    if not isinstance(d, dict) or key not in d:
        raise NewsletterConfigError(f"config/league_config.json: {where}.{key} is required "
                                    "(AN1; never defaulted)")
    return d[key]


def _number(v, where, *, positive=True):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (positive and v <= 0) or v < 0:
        raise NewsletterConfigError(f"config/league_config.json: {where} must be a "
                                    f"{'positive ' if positive else ''}number, not {v!r}")
    return v


def newsletter_config(cfg: dict) -> dict:
    """The newsletter keys, checked: {"publish", "recap", "model", "effort",
    "cap", "max_tokens", "web_search_max_uses", "prices"}."""
    nl = _need(cfg, "newsletter", "")
    publish = _need(nl, "publish", "newsletter")
    if publish not in ("approve", "auto"):
        raise NewsletterConfigError(f"newsletter.publish must be \"approve\" or \"auto\", not {publish!r}")
    recap = _need(nl, "recap", "newsletter")
    if recap not in ("api", "nick"):
        raise NewsletterConfigError(f"newsletter.recap must be \"api\" or \"nick\", not {recap!r}")
    d = _need(nl, "drafting", "newsletter")
    model = _need(d, "model", "newsletter.drafting")
    if not isinstance(model, str) or not model:
        raise NewsletterConfigError(f"newsletter.drafting.model must be a model id, not {model!r}")
    effort = _need(d, "effort", "newsletter.drafting")
    if effort not in EFFORTS:
        raise NewsletterConfigError(f"newsletter.drafting.effort must be one of {EFFORTS}, not {effort!r}")
    cap = _number(_need(d, "monthly_cap_usd", "newsletter.drafting"), "newsletter.drafting.monthly_cap_usd")
    mt = _need(d, "max_tokens", "newsletter.drafting")
    if not isinstance(mt, dict):
        raise NewsletterConfigError("newsletter.drafting.max_tokens must be {call: tokens}")
    max_tokens = {}
    for k in MAX_TOKEN_CALLS:
        v = _need(mt, k, "newsletter.drafting.max_tokens")
        if isinstance(v, bool) or not isinstance(v, int) or v < 1024:
            raise NewsletterConfigError(f"newsletter.drafting.max_tokens.{k} must be an integer >= 1024")
        max_tokens[k] = v
    extra = set(mt) - set(MAX_TOKEN_CALLS)
    if extra:
        raise NewsletterConfigError(f"newsletter.drafting.max_tokens has unknown calls {sorted(extra)}")
    uses = _need(d, "web_search_max_uses", "newsletter.drafting")
    if isinstance(uses, bool) or not isinstance(uses, int) or not 1 <= uses <= 20:
        raise NewsletterConfigError("newsletter.drafting.web_search_max_uses must be an integer 1-20")
    table = _need(d, "prices_usd_per_mtok", "newsletter.drafting")
    if not isinstance(table, dict) or model not in table:
        raise NewsletterConfigError(f"newsletter.drafting.prices_usd_per_mtok has no prices for {model!r}: "
                                    "the cost can't be computed, so nothing is called")
    prices = {}
    for k in PRICE_KEYS:
        prices[k] = _number(_need(table[model], k, f"newsletter.drafting.prices_usd_per_mtok.{model}"),
                            f"newsletter.drafting.prices_usd_per_mtok.{model}.{k}")
    return {"publish": publish, "recap": recap, "model": model, "effort": effort, "cap": float(cap),
            "max_tokens": max_tokens, "web_search_max_uses": uses, "prices": prices}


# =============================================================================
# money
# =============================================================================

@dataclass
class Usage:
    input_tokens: int = 0
    cache_write_5m: int = 0
    cache_write_1h: int = 0
    cache_read: int = 0
    output_tokens: int = 0
    web_searches: int = 0

    @classmethod
    def from_api(cls, u: dict) -> "Usage":
        u = u or {}
        cc = u.get("cache_creation") or {}
        w5 = int(cc.get("ephemeral_5m_input_tokens") or 0)
        w1 = int(cc.get("ephemeral_1h_input_tokens") or 0)
        total_w = int(u.get("cache_creation_input_tokens") or 0)
        if total_w and not (w5 or w1):
            w1 = total_w                       # no breakdown: count it at the dearer 1-hour rate
        return cls(int(u.get("input_tokens") or 0), w5, w1, int(u.get("cache_read_input_tokens") or 0),
                   int(u.get("output_tokens") or 0),
                   int(((u.get("server_tool_use") or {}).get("web_search_requests")) or 0))

    def add(self, o: "Usage") -> "Usage":
        return Usage(*(a + b for a, b in zip(self.astuple(), o.astuple())))

    def astuple(self):
        return (self.input_tokens, self.cache_write_5m, self.cache_write_1h, self.cache_read,
                self.output_tokens, self.web_searches)


def cost_usd(u: Usage, prices: dict) -> float:
    m = 1e6
    usd = (u.input_tokens * prices["input"] + u.cache_write_5m * prices["cache_write_5m"]
           + u.cache_write_1h * prices["cache_write_1h"] + u.cache_read * prices["cache_read"]
           + u.output_tokens * prices["output"]) / m + u.web_searches * prices["web_search_per_1000"] / 1000
    return round(usd, 6)


def request_chars(req: dict) -> int:
    """Characters of everything the request sends as input (the worst case's basis)."""
    return len(json.dumps({k: req.get(k) for k in ("system", "tools", "messages")}, ensure_ascii=False))


def worst_case_usd(req: dict, prices: dict, search_uses: int) -> float:
    tok_in = request_chars(req) / CHARS_PER_TOKEN + search_uses * SEARCH_INPUT_TOKENS
    rate_in = max(prices["input"], prices["cache_write_1h"], prices["cache_write_5m"])
    return round((tok_in * rate_in + int(req["max_tokens"]) * prices["output"]) / 1e6
                 + search_uses * prices["web_search_per_1000"] / 1000, 6)


class UsageLog:
    """data/newsletter_usage.jsonl: one row per API request, append-only."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def rows(self) -> list:
        if not self.path.is_file():
            return []
        out = []
        for i, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    raise ApiError(f"{self.path}: line {i} is not JSON: the month's spend can't be "
                                   "counted, so nothing is called") from None
        return out

    def month_total(self, now: datetime) -> float:
        ym = now.strftime("%Y-%m")
        return round(sum(float(r.get("usd") or 0) for r in self.rows() if str(r.get("at", ""))[:7] == ym), 6)

    def append(self, row: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


# =============================================================================
# the key
# =============================================================================

def redact(text, key: Optional[str]) -> str:
    """text with every occurrence of the key (and its last 12 characters) removed."""
    s = str(text)
    if key:
        s = s.replace(key, "[key]")
        if len(key) > 12:
            s = s.replace(key[-12:], "[key]")
    return s


def read_key(env=None) -> str:
    env = os.environ if env is None else env
    k = (env.get(KEY_ENV) or "").strip()
    if not k:
        raise ApiError(f"the secret {KEY_ENV} is not set (newsletter-state -> Settings -> Secrets)")
    return k


# =============================================================================
# the stream
# =============================================================================

@dataclass
class Reply:
    blocks: list
    stop: Optional[str]
    usage: Usage = field(default_factory=Usage)


EST_CHARS_PER_TOKEN = 3.3        # a broken answer's output tokens, from the text that arrived


def read_stream(lines) -> Reply:
    """Assemble an SSE stream (an iterable of text lines) into whole content
    blocks, the stop reason and the usage. A stream that breaks part way raises
    an ApiError that carries what it had cost by then (.usage)."""
    blocks, start_u, delta_u = {}, {}, {}
    try:
        return _read_stream(lines, blocks, start_u, delta_u)
    except (ApiError, *NETWORK_ERRORS) as e:
        err = e if isinstance(e, ApiError) else ApiError(
            f"the connection broke part way through the answer ({type(e).__name__}: {e})")
        if start_u:                                # it had started: what it read and wrote is billed
            u = {**start_u, **{k: v for k, v in delta_u.items() if v is not None}}
            chars = sum(len(b.get("text") or "") + len(b.get("thinking") or "") for b in blocks.values())
            u["output_tokens"] = max(int(u.get("output_tokens") or 0), int(chars / EST_CHARS_PER_TOKEN))
            err.usage = Usage.from_api(u)
        raise err from None


def _read_stream(lines, blocks: dict, start_u: dict, delta_u: dict) -> Reply:
    partial = {}
    stop = None
    for raw in lines:
        line = raw.strip() if isinstance(raw, str) else raw.decode("utf-8").strip()
        if not line.startswith("data:"):
            continue
        try:
            ev = json.loads(line[5:].strip())
        except json.JSONDecodeError:
            continue
        t = ev.get("type")
        at = ev.get("index")
        if t == "message_start":
            start_u.update((ev.get("message") or {}).get("usage") or {})
        elif t == "content_block_start":
            b = dict(ev.get("content_block") or {})
            if b.get("type") == "text":
                b.setdefault("text", "")
                if not b.get("citations"):
                    b.pop("citations", None)
            elif b.get("type") == "thinking":
                b.setdefault("thinking", "")
                b.setdefault("signature", "")
            elif b.get("type") in ("tool_use", "server_tool_use"):
                partial[at] = ""
            blocks[at] = b
        elif t == "content_block_delta":
            d = ev.get("delta") or {}
            b = blocks.setdefault(at, {"type": "text", "text": ""})
            dt = d.get("type")
            if dt == "text_delta":
                b["text"] = b.get("text", "") + d.get("text", "")
            elif dt == "thinking_delta":
                b["thinking"] = b.get("thinking", "") + d.get("thinking", "")
            elif dt == "signature_delta":
                b["signature"] = b.get("signature", "") + d.get("signature", "")
            elif dt == "input_json_delta":
                partial[at] = partial.get(at, "") + (d.get("partial_json") or "")
            elif dt == "citations_delta":
                b.setdefault("citations", []).append(d.get("citation"))
        elif t == "content_block_stop":
            b = blocks.get(at)
            if b is not None and at in partial:
                try:
                    b["input"] = json.loads(partial[at]) if partial[at] else (b.get("input") or {})
                except json.JSONDecodeError:
                    raise ApiError("a tool call's input arrived broken") from None
        elif t == "message_delta":
            if ev.get("usage"):
                delta_u.clear()
                delta_u.update(ev["usage"])
            stop = (ev.get("delta") or {}).get("stop_reason") or stop
        elif t == "error":
            raise ApiError(f"the stream reported an error: {((ev.get('error') or {}).get('type')) or 'error'}")
    if stop is None:
        raise ApiError("the stream ended without a stop reason (broken)")
    merged = dict(start_u)
    for k, v in (delta_u or {}).items():       # message_delta carries the final counts
        if v is not None:
            merged[k] = v
    out = [blocks[i] for i in sorted(blocks)]
    out = [b for b in out if not (b.get("type") == "text" and not b.get("text"))]
    return Reply(out, stop, Usage.from_api(merged))


def reply_text(blocks: list) -> str:
    """The answer's text: the text blocks after the last search result (what
    came before is the model talking about its searches), joined."""
    last = -1
    for i, b in enumerate(blocks):
        if b.get("type") in ("web_search_tool_result", "server_tool_use", "tool_result",
                             "code_execution_tool_result"):
            last = i
    return "".join(b.get("text", "") for b in blocks[last + 1:] if b.get("type") == "text")


class Client:
    """The real API. send(request) -> Reply. Raises ApiError (redacted)."""

    def __init__(self, key: str, *, opener=None, sleep=time.sleep):
        if not key:
            raise ApiError(f"the secret {KEY_ENV} is not set")
        self._key = key
        self._open = opener or urllib.request.urlopen
        self._sleep = sleep

    def send(self, req: dict) -> Reply:
        body = json.dumps(dict(req, stream=True)).encode("utf-8")
        last = None
        for attempt in range(RETRIES):
            r = urllib.request.Request(API_URL, data=body, method="POST", headers={
                "x-api-key": self._key, "anthropic-version": API_VERSION,
                "content-type": "application/json", "accept": "text/event-stream"})
            try:
                with self._open(r, timeout=TIMEOUT_S) as resp:
                    return read_stream(resp)
            except urllib.error.HTTPError as e:
                kind = f"status {e.code}"
                try:
                    kind = (json.loads(e.read().decode("utf-8")).get("error") or {}).get("type") or kind
                except Exception:   # noqa: BLE001 -- keep the status; never the body itself
                    pass
                last = ApiError(redact(f"the API refused the request: {kind} (HTTP {e.code})", self._key))
                if e.code not in RETRY_STATUSES:
                    raise last from None
            except urllib.error.URLError as e:
                last = ApiError(redact(f"the API could not be reached: {e.reason}", self._key))
            except ApiError as e:
                err = ApiError(redact(str(e), self._key))
                err.usage = e.usage
                raise err from None
            except NETWORK_ERRORS as e:            # before the answer began (read_stream names a later one)
                last = ApiError(redact(f"the API could not be reached: {type(e).__name__}: {e}", self._key))
            self._sleep(10 * (attempt + 1))
        raise last


class FakeClient:
    """Tests and the dry run: answer(request) -> (text, usage dict). Records
    every request it was sent."""

    def __init__(self, answer: Callable[[dict], tuple]):
        self.answer = answer
        self.requests = []

    def send(self, req: dict) -> Reply:
        self.requests.append(json.loads(json.dumps(req)))
        text, usage = self.answer(req)
        return Reply([{"type": "text", "text": text}], "end_turn", Usage.from_api(usage or {}))


# =============================================================================
# a conversation: the cached uploads, the turns, the cap and the log
# =============================================================================

class Conversation:
    """One API conversation over the week's uploads.

    The request's prefix is the same in every call of a run -- the tools (web
    search), the system prompt, then the uploads as documents with a 1-hour
    cache breakpoint after the last -- so the three parts, the editor pass, the
    fix rounds and a revision all read the uploads from the cache. The newest
    user turn carries a second (5-minute) breakpoint, so a part reads the
    earlier parts from the cache too."""

    def __init__(self, client, nc: dict, *, system: str, uploads: list, usage_log: UsageLog,
                 now: Callable[[], datetime], run: str, week: int, echo=print, key: str = None):
        self.client, self.nc, self.system = client, nc, system
        self.uploads = uploads            # [(name, text)]
        self.log, self.now, self.run, self.week = usage_log, now, run, week
        self.echo = echo
        self.key = key
        self.messages = []
        self.spend = {"usage": Usage(), "usd": 0.0, "calls": []}     # shared by fresh() conversations

    @property
    def usd(self) -> float:
        """This run's dollars, every conversation from the first one's fresh() included."""
        return self.spend["usd"]

    @property
    def calls(self) -> list:
        return self.spend["calls"]

    @property
    def total(self) -> Usage:
        return self.spend["usage"]

    def tools(self) -> list:
        return [{"type": "web_search_20250305", "name": "web_search",
                 "max_uses": self.nc["web_search_max_uses"]}]

    def upload_blocks(self) -> list:
        out = [{"type": "document", "title": name,
                "source": {"type": "text", "media_type": "text/plain", "data": text}}
               for name, text in self.uploads]
        if out:
            out[-1]["cache_control"] = {"type": "ephemeral", "ttl": "1h"}
        return out

    def fresh(self) -> "Conversation":
        """A new conversation on the same uploads (the editor, the fix rounds, a revision)."""
        c = Conversation(self.client, self.nc, system=self.system, uploads=self.uploads,
                         usage_log=self.log, now=self.now, run=self.run, week=self.week,
                         echo=self.echo, key=self.key)
        c.spend = self.spend                                             # one run's spend
        return c

    def _request(self, max_tokens: int) -> dict:
        msgs = json.loads(json.dumps(self.messages))
        for m in msgs[1:]:
            if isinstance(m.get("content"), list):
                for b in m["content"]:
                    b.pop("cache_control", None)
        last = msgs[-1]
        if len(msgs) > 1 and last["role"] == "user" and isinstance(last["content"], list) and last["content"]:
            last["content"][-1]["cache_control"] = {"type": "ephemeral"}
        return {"model": self.nc["model"], "max_tokens": int(max_tokens),
                "thinking": {"type": "adaptive"}, "output_config": {"effort": self.nc["effort"]},
                "system": [{"type": "text", "text": self.system}],
                "tools": self.tools(), "messages": msgs}

    def ask(self, text: str, call: str, kind: str) -> str:
        """Send a user turn; return the answer's text. kind names the max_tokens."""
        content = ([*self.upload_blocks()] if not self.messages else []) + [{"type": "text", "text": text}]
        self.messages.append({"role": "user", "content": content})
        for hop in range(PAUSE_TURN_LIMIT + 1):
            req = self._request(self.nc["max_tokens"][kind])
            spent = self.log.month_total(self.now())
            worst = worst_case_usd(req, self.nc["prices"], self.nc["web_search_max_uses"])
            if spent + worst > self.nc["cap"]:
                raise CapRefused(
                    f"{call}: this month's newsletter spend is ${spent:.2f}; this call could cost up to "
                    f"${worst:.2f}, which would pass the ${self.nc['cap']:.2f} cap "
                    "(newsletter.drafting.monthly_cap_usd). Nothing was sent.")
            t0 = time.monotonic()
            broke = None
            try:
                rep = self.client.send(req)
            except ApiError as e:
                broke = ApiError(redact(f"{call}: {e}", self.key))
                if e.usage is None:
                    raise broke from None
                rep = Reply([], "broken", e.usage)      # billed all the same: it gets its row, then stops
            secs = round(time.monotonic() - t0, 1)
            usd = cost_usd(rep.usage, self.nc["prices"])
            row = {"at": self.now().isoformat(timespec="seconds"), "run": self.run, "week": self.week,
                   "call": call + (f" (continued {hop})" if hop else ""), "model": self.nc["model"],
                   "effort": self.nc["effort"], "input_tokens": rep.usage.input_tokens,
                   "cache_write_5m": rep.usage.cache_write_5m, "cache_write_1h": rep.usage.cache_write_1h,
                   "cache_read": rep.usage.cache_read, "output_tokens": rep.usage.output_tokens,
                   "web_searches": rep.usage.web_searches, "stop": rep.stop, "seconds": secs,
                   "prices_usd_per_mtok": self.nc["prices"], "usd": usd}
            self.log.append(row)
            self.spend["usage"] = self.spend["usage"].add(rep.usage)
            self.spend["usd"] = round(self.spend["usd"] + usd, 6)
            self.spend["calls"].append(row)
            self.echo(f"  {row['call']}: {rep.usage.input_tokens:,} in, {rep.usage.cache_read:,} cached, "
                      f"{rep.usage.cache_write_1h + rep.usage.cache_write_5m:,} written to the cache, "
                      f"{rep.usage.output_tokens:,} out, {rep.usage.web_searches} searches, {secs} s, "
                      f"${usd:.4f}")
            if broke is not None:
                raise broke
            self.messages.append({"role": "assistant", "content": rep.blocks})
            if rep.stop == "pause_turn":
                continue
            if rep.stop == "max_tokens":
                raise ApiError(f"{call}: the answer ran out of room (max_tokens "
                               f"{self.nc['max_tokens'][kind]:,}: newsletter.drafting.max_tokens.{kind})")
            if rep.stop not in ("end_turn", "stop_sequence"):
                raise ApiError(f"{call}: the answer stopped with {rep.stop!r}")
            # a paused turn's earlier pieces are this turn too: take the text after
            # the last search across all of this turn's assistant messages
            turn = []
            for m in reversed(self.messages):
                if m["role"] != "assistant":
                    break
                turn = list(m["content"]) + turn
            text_out = reply_text(turn)
            if not text_out.strip():
                raise ApiError(f"{call}: the answer had no text")
            return text_out
        raise ApiError(f"{call}: still paused after {PAUSE_TURN_LIMIT} continuations")
