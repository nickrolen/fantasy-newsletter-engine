// The hub's GM chat: one Cloudflare Worker (claude/HUB_GM_CHAT_DESIGN_2026-12-01.md,
// phase a). No secret is in this file: ANTHROPIC_API_KEY and UPLOAD_TOKEN are
// Worker secrets (wrangler secret put), and everything else is in wrangler.toml.
//
// The chat page itself is static (public/, Workers static assets, its headers
// in public/_headers) and lives on THIS address, not the hub's (Nick, 12-02):
// every GitHub Pages site on the account shares nickrolen.github.io, so a page
// there could read a saved sign-in. Only this address's own pages may call the
// routes below; there is no CORS.
//
//   GET  /health                      is it up; the snapshot's time
//   GET  /config                      the managers and the hub's address (the page's)
//   POST /snapshot   (upload token)   the league snapshot, after each cloud run
//   POST /salt       {manager}        his salt, so a phone can derive his keys
//   POST /claim      {invite, salt, verifier, manager?}   first use of an invite;
//                                     answers {manager}: the code says whose it is
//   POST /history    {manager, token, limit?}            his stored turns (encrypted),
//                                     today's count, the run, his starter questions
//   POST /chat       {manager, token, turns, message}    the GM's answer, streamed
//   POST /store      {manager, token, turns:[{role, iv, ct}]}   save turns (encrypted)
//   POST /clear      {manager, token}                    delete his stored turns
//
// Privacy: the browser derives the token and the encryption key from the
// passphrase (src/client_crypto.js). The Worker keeps SHA-256(token) and the
// ciphertexts, and sees a turn's plain text only while answering it; it logs no
// message text. Invites are created with wrangler (scripts/gm_invite.py).

import { GENERAL, managerBlock, snapshotBlock } from "./prompt.js";

export const LIMITS = {
  snapshotBytes: 400_000,
  bodyBytes: 120_000,
  messageChars: 4_000,
  turnChars: 8_000,
  historyTurns: 20,
  storeTurns: 2,
  ctChars: 64_000,
  keepTurns: 500,
  failuresBeforeLock: 10,          // per manager AND address (review 12-01: no griefing a friend's lockout)
  managerFailuresBeforeLock: 200,  // per manager, any address: the backstop
  lockSeconds: 3600,
  maxTokens: 8000,          // thinking + the answer (Sonnet 5.5 thinks first by default)
};

// USD per million tokens. Cache writes are the 5-minute kind.
export const PRICES = {
  "claude-sonnet-5-5": { input: 2.0, output: 10.0, cacheRead: 0.1, cacheWrite: 2.5 },
  "claude-haiku-5-5": { input: 0.1, output: 0.5, cacheRead: 0.01, cacheWrite: 0.125 },
};

const enc = new TextEncoder();

export class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export function managers(env) {
  return String(env.MANAGERS || "").split(",").map((s) => s.trim()).filter(Boolean);
}

export function leagueDay(now = new Date()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit",
    day: "2-digit" }).format(now);
}

export async function sha256(text) {
  const d = await crypto.subtle.digest("SHA-256", enc.encode(String(text)));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Constant time for equal-length strings (both sides are SHA-256 hex here).
export function sameText(a, b) {
  a = String(a); b = String(b);
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) | 0) ^ (b.charCodeAt(i) | 0);
  return diff === 0;
}

export function normInvite(code) {
  return String(code || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
}

export function cost(model, u) {
  const p = PRICES[model];
  if (!p) return null;
  const m = (n, r) => ((n || 0) * r) / 1e6;
  return Math.round((m(u.input_tokens, p.input) + m(u.output_tokens, p.output) + m(u.cache_read, p.cacheRead)
    + m(u.cache_write, p.cacheWrite)) * 1e6) / 1e6;
}

const API_HEADERS = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'" };

function json(status, body) {
  return new Response(JSON.stringify(body), { status,
    headers: { "Content-Type": "application/json; charset=utf-8", ...API_HEADERS } });
}

async function readJson(request, maxBytes, withText = false) {
  const raw = request.headers.get("Content-Length");
  if (raw === null) throw new HttpError(411, "a body needs a Content-Length");   // never buffer an unbounded body
  const len = Number(raw);
  if (!Number.isFinite(len) || len > maxBytes) throw new HttpError(413, "too large");
  const text = await request.text();
  if (text.length > maxBytes) throw new HttpError(413, "too large");
  let v;
  try { v = JSON.parse(text); } catch { throw new HttpError(400, "the body is not a JSON object"); }
  if (!v || typeof v !== "object" || Array.isArray(v)) throw new HttpError(400, "the body is not a JSON object");
  return withText ? { v, text } : v;
}

function needManager(env, m) {
  if (typeof m !== "string" || !managers(env).includes(m)) throw new HttpError(400, "unknown manager");
  return m;
}

function nowSec() {
  return Math.floor(Date.now() / 1000);
}

// ---------------------------------------------------------------- auth

export async function authenticate(env, body, ip = "unknown") {
  const m = needManager(env, body.manager);
  if (typeof body.token !== "string" || body.token.length < 20 || body.token.length > 200) {
    throw new HttpError(401, "not signed in");
  }
  const now = nowSec();
  const a = await env.DB.prepare("SELECT verifier_hash, failures, locked_until FROM accounts WHERE manager = ?").bind(m).first();
  if (!a) throw new HttpError(401, "not set up: ask Nick for an invite");
  const f = await env.DB.prepare("SELECT locked_until FROM auth_failures WHERE manager = ? AND ip = ?").bind(m, ip).first();
  if ((a.locked_until || 0) > now || (f?.locked_until || 0) > now) {
    throw new HttpError(429, "too many wrong passphrases: try again in an hour");
  }
  if (!sameText(await sha256(body.token), a.verifier_hash)) {
    // One statement each, so parallel guesses can't all read the same count (review 12-01).
    // In SQLite every SET expression sees the row's old values.
    const L = LIMITS.failuresBeforeLock, B = LIMITS.managerFailuresBeforeLock, lock = now + LIMITS.lockSeconds;
    await env.DB.batch([
      env.DB.prepare(
        "INSERT INTO auth_failures (manager, ip, failures, locked_until) VALUES (?, ?, 1, 0) "
        + "ON CONFLICT(manager, ip) DO UPDATE SET "
        + "failures = CASE WHEN failures + 1 >= ? THEN 0 ELSE failures + 1 END, "
        + "locked_until = CASE WHEN failures + 1 >= ? THEN ? ELSE locked_until END").bind(m, ip, L, L, lock),
      env.DB.prepare(
        "UPDATE accounts SET failures = CASE WHEN failures + 1 >= ? THEN 0 ELSE failures + 1 END, "
        + "locked_until = CASE WHEN failures + 1 >= ? THEN ? ELSE locked_until END WHERE manager = ?")
        .bind(B, B, lock, m),
    ]);
    throw new HttpError(401, "wrong passphrase");
  }
  await env.DB.prepare("DELETE FROM auth_failures WHERE manager = ? AND ip = ?").bind(m, ip).run();
  if (a.failures) await env.DB.prepare("UPDATE accounts SET failures = 0 WHERE manager = ?").bind(m).run();
  return m;
}

// ---------------------------------------------------------------- handlers

async function handleSnapshot(request, env) {
  const auth = request.headers.get("Authorization") || "";
  const want = env.UPLOAD_TOKEN ? `Bearer ${env.UPLOAD_TOKEN}` : null;
  if (!want || !sameText(await sha256(auth), await sha256(want))) throw new HttpError(401, "bad upload token");
  const { v: snap, text } = await readJson(request, LIMITS.snapshotBytes, true);
  if (snap.schema !== 1 || !snap.teams || typeof snap.teams !== "object") {
    throw new HttpError(400, "not a schema-1 snapshot with teams");
  }
  const missing = managers(env).filter((m) => !snap.teams[m]);
  if (missing.length) throw new HttpError(400, `the snapshot has no team for ${missing.join(", ")}`);
  await env.KV.put("snapshot", text, { metadata: { built_at: snap.built_at || null, chars: text.length } });
  return { stored: snap.built_at || "ok", chars: text.length };
}

async function handleSalt(env, body) {
  const m = needManager(env, body.manager);
  const a = await env.DB.prepare("SELECT salt FROM accounts WHERE manager = ?").bind(m).first();
  if (!a) throw new HttpError(404, "not set up: ask Nick for an invite");
  return { salt: a.salt };
}

async function handleClaim(env, body) {
  const m = body.manager === undefined ? null : needManager(env, body.manager);   // the page sends none
  const code = normInvite(body.invite);
  if (code.length < 8) throw new HttpError(400, "that invite code is too short");
  if (typeof body.salt !== "string" || !/^[A-Za-z0-9_-]{22}$/.test(body.salt)) throw new HttpError(400, "bad salt");
  if (typeof body.verifier !== "string" || body.verifier.length < 20 || body.verifier.length > 200) {
    throw new HttpError(400, "bad verifier");
  }
  const h = await sha256(code);
  const vh = await sha256(body.verifier);
  const ts = new Date().toISOString();
  // Use the invite first, alone: only one claim can change the row (review 12-01: two taps at once).
  // The row says whose code it is; a manager sent along (the CLI) must match it.
  const used = await env.DB.prepare(
    "UPDATE invites SET used_at = ? WHERE code_hash = ? AND (? IS NULL OR manager = ?) AND used_at IS NULL "
    + "AND expires_at >= ? RETURNING manager").bind(ts, h, m, m, nowSec()).first();
  const owner = used?.manager;
  if (!owner || !managers(env).includes(owner)) {
    throw new HttpError(403, "that invite code isn't valid (used, expired, or for someone else): ask Nick for a new one");
  }
  // A new passphrase makes the old history unreadable, so it is deleted.
  await env.DB.batch([
    env.DB.prepare("DELETE FROM messages WHERE manager = ?").bind(owner),
    env.DB.prepare("DELETE FROM auth_failures WHERE manager = ?").bind(owner),
    env.DB.prepare(
      "INSERT INTO accounts (manager, salt, verifier_hash, created_at, failures, locked_until) VALUES (?, ?, ?, ?, 0, 0) "
      + "ON CONFLICT(manager) DO UPDATE SET salt = excluded.salt, verifier_hash = excluded.verifier_hash, "
      + "created_at = excluded.created_at, failures = 0, locked_until = 0").bind(owner, body.salt, vh, ts),
  ]);
  return { ok: true, manager: owner };
}

// The three questions a new chat offers (Nick, 12-02). The third names his
// biggest remaining regular-season week and its opponent, from the snapshot.
export function starters(snap, m) {
  const out = ["Where are my title odds decided?", "What's my best move this week?"];
  const weeks = snap?.stakes?.teams?.[m]?.weeks || {};
  let best = null;
  for (const [w, r] of Object.entries(weeks)) {
    if (!r || typeof r.leverage !== "number" || !r.opponent) continue;
    if (!best || r.leverage > best.lev) best = { w: Number(w), lev: r.leverage, opp: String(r.opponent) };
  }
  out.push(best ? `How do I beat ${best.opp} in week ${best.w}?` : "Which weeks matter most for my title odds?");
  return out;
}

async function handleHistory(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const limit = Math.max(1, Math.min(200, Math.floor(Number(body.limit)) || 50));
  const r = await env.DB.prepare(
    "SELECT id, ts, role, iv, ct FROM messages WHERE manager = ? ORDER BY id DESC LIMIT ?").bind(m, limit).all();
  const u = await env.DB.prepare("SELECT messages FROM usage WHERE manager = ? AND day = ?").bind(m, leagueDay()).first();
  let snap = null;
  try { snap = JSON.parse((await env.KV.get("snapshot")) || "null"); } catch { /* the page works without it */ }
  return { manager: m, turns: (r.results || []).reverse(),
    today: { messages: u?.messages || 0, cap: intVar(env.DAILY_MESSAGES, 40) },
    run: snap?.run?.label || null, starters: starters(snap, m) };
}

async function handleClear(env, body, ip) {
  const m = await authenticate(env, body, ip);
  await env.DB.prepare("DELETE FROM messages WHERE manager = ?").bind(m).run();
  return { cleared: true };
}

async function handleStore(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const turns = body.turns;
  if (!Array.isArray(turns) || !turns.length || turns.length > LIMITS.storeTurns) throw new HttpError(400, "bad turns");
  const ts = new Date().toISOString();
  const stmts = [];
  for (const t of turns) {
    if (!t || !["user", "assistant"].includes(t.role)) throw new HttpError(400, "bad role");
    for (const k of ["iv", "ct"]) {
      if (typeof t[k] !== "string" || !/^[A-Za-z0-9_-]+$/.test(t[k]) || t[k].length > LIMITS.ctChars) {
        throw new HttpError(400, `bad ${k}`);
      }
    }
    stmts.push(env.DB.prepare("INSERT INTO messages (manager, ts, role, iv, ct) VALUES (?, ?, ?, ?, ?)")
      .bind(m, ts, t.role, t.iv, t.ct));
  }
  stmts.push(env.DB.prepare(
    "DELETE FROM messages WHERE manager = ? AND id NOT IN (SELECT id FROM messages WHERE manager = ? ORDER BY id DESC LIMIT ?)")
    .bind(m, m, LIMITS.keepTurns));
  await env.DB.batch(stmts);
  return { stored: turns.length };
}

export function cleanTurns(turns) {
  if (turns === undefined) return [];
  if (!Array.isArray(turns)) throw new HttpError(400, "turns must be a list");
  const out = [];
  for (const t of turns.slice(-LIMITS.historyTurns)) {
    if (!t || !["user", "assistant"].includes(t.role) || typeof t.text !== "string") throw new HttpError(400, "bad turn");
    let text = t.text.slice(0, LIMITS.turnChars);
    if (/[\uD800-\uDBFF]$/.test(text)) text = text.slice(0, -1);      // never half an emoji
    if (!text.trim()) continue;
    const last = out[out.length - 1];
    if (last && last.role === t.role) last.content += "\n\n" + text;   // the API wants turns to alternate
    else out.push({ role: t.role, content: text });
  }
  while (out.length && out[0].role !== "user") out.shift();            // and to start with the user
  if (out.length && out[out.length - 1].role === "user") out.pop();    // the new message is the last user turn
  return out;
}

// One statement: counts the message only while under the cap, so parallel requests can't pass it
// (review 12-01). A message counts even if Anthropic then fails: the cap is on asking.
async function bumpMessages(env, m, day, cap) {
  const r = await env.DB.prepare(
    "INSERT INTO usage (manager, day, messages, input_tokens, output_tokens, cache_read, cache_write, cost_usd) "
    + "VALUES (?, ?, 1, 0, 0, 0, 0, 0) ON CONFLICT(manager, day) DO UPDATE SET messages = messages + 1 "
    + "WHERE usage.messages < ? RETURNING messages").bind(m, day, cap).first();
  return !!r;
}

export function intVar(v, dflt) {
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? n : dflt;
}

async function addUsage(env, m, day, u, usd) {
  await env.DB.prepare(
    "UPDATE usage SET input_tokens = input_tokens + ?, output_tokens = output_tokens + ?, cache_read = cache_read + ?, "
    + "cache_write = cache_write + ?, cost_usd = cost_usd + ? WHERE manager = ? AND day = ?")
    .bind(u.input_tokens || 0, u.output_tokens || 0, u.cache_read || 0, u.cache_write || 0, usd || 0, m, day).run();
}

export function buildRequest(env, m, snapshotText, turns, message, today) {
  return {
    model: env.MODEL,
    max_tokens: LIMITS.maxTokens,
    stream: true,
    // Adaptive thinking is Sonnet 5.5's default; effort sets how much it thinks (and costs).
    // 12-01: at the default (high) the first answer spent 1,500 tokens thinking and wrote nothing.
    thinking: { type: "adaptive" },
    output_config: { effort: env.EFFORT || "medium" },
    system: [
      { type: "text", text: GENERAL },
      { type: "text", text: snapshotBlock(snapshotText), cache_control: { type: "ephemeral" } },
      { type: "text", text: managerBlock(m, today) },
    ],
    messages: [...turns, { role: "user", content: message }],
  };
}

// Anthropic's stream -> the panel's: "event: text" {t}, then "event: done"
// {usage, cost_usd} or "event: error" {error}. Usage is recorded when it ends.
export function relay(upstream, onEnd) {
  const { readable, writable } = new TransformStream();
  const w = writable.getWriter();
  const send = (event, data) => w.write(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
  const usage = { input_tokens: 0, output_tokens: 0, cache_read: 0, cache_write: 0 };
  let wrote = false, saidThinking = false, stop = null;
  const pump = (async () => {
    const reader = upstream.body.getReader();
    let failed = null;
    const dec = new TextDecoder();
    let buf = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, i);
          buf = buf.slice(i + 2);
          const line = block.split("\n").find((l) => l.startsWith("data:"));
          if (!line) continue;
          let ev;
          try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
          if (ev.type === "message_start" && ev.message?.usage) {
            const u = ev.message.usage;
            usage.input_tokens = u.input_tokens || 0;
            usage.cache_read = u.cache_read_input_tokens || 0;
            usage.cache_write = u.cache_creation_input_tokens || 0;
            usage.output_tokens = u.output_tokens || 0;
          } else if (ev.type === "content_block_start" && ev.content_block?.type === "thinking" && !saidThinking) {
            saidThinking = true;
            await send("status", { thinking: true });        // the panel shows "thinking…"; the thoughts stay unsent
          } else if (ev.type === "content_block_delta" && ev.delta?.type === "text_delta") {
            wrote = true;
            await send("text", { t: ev.delta.text });
          } else if (ev.type === "message_delta") {
            if (ev.usage) usage.output_tokens = ev.usage.output_tokens ?? usage.output_tokens;
            if (ev.delta?.stop_reason) stop = ev.delta.stop_reason;
          } else if (ev.type === "error") {
            failed = ev.error?.type || "error";
          }
        }
      }
    } catch (e) {
      failed = failed || "stream_broken";               // the client left, or Anthropic's stream broke
      try { await reader.cancel(); } catch { /* already closed */ }   // stop generating (and billing)
    }
    if (!failed && !wrote) failed = stop === "max_tokens" ? "it ran out of room before answering" : "no answer";
    else if (!failed && stop === "max_tokens") failed = null;   // a cut-off answer still arrives; the panel says so
    let usd = null;
    try { usd = await onEnd(usage); } catch { /* the usage row is best effort; the answer still ends */ }
    try {
      if (failed) await send("error", { error: `the answer stopped early (${failed}): try again` });
      else await send("done", { usage, cost_usd: usd, stop_reason: stop });
    } catch { /* the client is gone */ }
    try { await w.close(); } catch { /* the client is gone */ }
  })();
  return { readable, done: pump };
}

async function handleChat(request, env, ctx, body, ip) {
  const m = await authenticate(env, body, ip);
  const message = typeof body.message === "string" ? body.message.trim() : "";
  if (!message) throw new HttpError(400, "an empty message");
  if (message.length > LIMITS.messageChars) throw new HttpError(400, `messages are limited to ${LIMITS.messageChars} characters`);
  const turns = cleanTurns(body.turns);
  const snap = await env.KV.get("snapshot");
  if (!snap) throw new HttpError(503, "the league snapshot isn't there yet: it arrives after the next run");
  const day = leagueDay();
  const cap = intVar(env.DAILY_MESSAGES, 40);
  const monthCap = intVar(env.MONTHLY_USD_PER_MANAGER, 7);
  const spent = await env.DB.prepare("SELECT COALESCE(SUM(cost_usd), 0) AS usd FROM usage WHERE manager = ? AND day LIKE ?")
    .bind(m, day.slice(0, 7) + "-%").first();
  if ((spent?.usd || 0) >= monthCap) {
    throw new HttpError(429, "you've used this month's GM budget: it resets on the 1st (Pacific)");
  }
  if (!(await bumpMessages(env, m, day, cap))) {
    throw new HttpError(429, `you've used today's ${cap} messages: they reset at midnight Pacific`);
  }
  const up = await fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" },
    body: JSON.stringify(buildRequest(env, m, snap, turns, message, day)),
  });
  if (!up.ok || !up.body) {
    let kind = `status ${up.status}`;
    try { kind = (await up.json())?.error?.type || kind; } catch { /* keep the status */ }
    // never the upstream body itself: it could echo the request
    throw new HttpError(up.status === 429 || up.status === 529 ? 503 : 502,
      kind === "billing_error" || /credit/i.test(kind) ? "the GM is out of credit this month" : `the GM couldn't answer (${kind})`);
  }
  const { readable, done } = relay(up, async (u) => {
    const usd = cost(env.MODEL, u);
    await addUsage(env, m, day, u, usd);
    return usd;
  });
  ctx.waitUntil(done);
  return new Response(readable, { status: 200,
    headers: { "Content-Type": "text/event-stream; charset=utf-8", ...API_HEADERS } });
}

// ---------------------------------------------------------------- the router

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const origin = request.headers.get("Origin");
    const ip = request.headers.get("CF-Connecting-IP") || "unknown";
    try {
      // Only this address's own pages: a browser request from any other site
      // (the hub included) is refused, and no CORS is ever granted (12-02).
      if (origin && origin !== url.origin) throw new HttpError(403, "origin not allowed");
      if (request.method === "GET" && url.pathname === "/health") {
        const s = await env.KV.getWithMetadata("snapshot");
        return json(200, { ok: true, snapshot_built_at: s?.metadata?.built_at || null });
      }
      if (request.method === "GET" && url.pathname === "/config") {
        return json(200, { managers: managers(env), hub: env.HUB_URL || null });
      }
      if (request.method !== "POST") throw new HttpError(404, "not found");
      if (url.pathname === "/snapshot") {
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleSnapshot(request, env));
      }
      const body = await readJson(request, LIMITS.bodyBytes);
      switch (url.pathname) {
        case "/salt": return json(200, await handleSalt(env, body));
        case "/claim": return json(200, await handleClaim(env, body));
        case "/history": return json(200, await handleHistory(env, body, ip));
        case "/store": return json(200, await handleStore(env, body, ip));
        case "/clear": return json(200, await handleClear(env, body, ip));
        case "/chat": return await handleChat(request, env, ctx, body, ip);
        default: throw new HttpError(404, "not found");
      }
    } catch (e) {
      if (e instanceof HttpError) return json(e.status, { error: e.message });
      console.error("gm-worker:", e && e.name, e && e.message);       // no request body is ever logged
      return json(500, { error: "the GM hit an error" });
    }
  },
};
