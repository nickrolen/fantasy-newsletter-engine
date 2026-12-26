// The GM Worker's tests: node --test (no dependencies). D1 is played by
// node:sqlite with the real schema.sql, KV by a Map, Anthropic by a fake fetch.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { LIMITS, cleanTurns, cost, normInvite, sha256, leagueDay, starters } from "../src/index.js";
import { deriveKeys, newSalt, seal as seal3, open as open4, aadFor } from "../public/client_crypto.js";

// Marcus's turns: sealed with his name and the role as associated data
const seal = (key, text, role = "user", m = "Marcus") => seal3(key, text, aadFor(m, role));
const open = (key, iv, ct, role = "user", m = "Marcus") => open4(key, iv, ct, aadFor(m, role));

const SELF = "https://gm.test";                     // the Worker's own address: the chat page's origin
const HUB_URL = "https://nickrolen.github.io/newsletter-hub/";
const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const ITER = 1000;                                  // the panel uses 600,000; tests stay fast

function d1() {
  const db = new DatabaseSync(":memory:");
  db.exec(SCHEMA);
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a),
    first: async () => db.prepare(sql).get(...args) ?? null,
    all: async () => ({ results: db.prepare(sql).all(...args) }),
    run: async () => { const r = db.prepare(sql).run(...args); return { success: true, meta: { changes: r.changes } }; },
    _run: () => db.prepare(sql).run(...args),
  });
  return {
    raw: db,
    prepare: (sql) => stmt(sql),
    batch: async (stmts) => {
      db.exec("BEGIN");
      try { for (const s of stmts) s._run(); db.exec("COMMIT"); } catch (e) { db.exec("ROLLBACK"); throw e; }
      return stmts.map(() => ({ success: true }));
    },
  };
}

function kv() {
  const m = new Map();
  return {
    put: async (k, v, o = {}) => { m.set(k, { v, meta: o.metadata ?? null }); },
    get: async (k) => (m.has(k) ? m.get(k).v : null),
    getWithMetadata: async (k) => (m.has(k) ? { value: m.get(k).v, metadata: m.get(k).meta } : { value: null, metadata: null }),
  };
}

let env, waits;
const ctx = { waitUntil: (p) => waits.push(p) };

beforeEach(() => {
  env = { DB: d1(), KV: kv(), HUB_URL, MANAGERS: "Marcus,Tyler,Dana,Jordan",
    MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40", ANTHROPIC_API_KEY: "sk-test-key", UPLOAD_TOKEN: "up-test-token" };
  waits = [];
});

async function call(path, body, { origin = SELF, method = "POST", headers = {}, ip = "198.51.100.7", noLength = false } = {}) {
  const h = { "Content-Type": "application/json", "CF-Connecting-IP": ip, ...headers };
  if (origin) h.Origin = origin;
  const text = method === "GET" || method === "OPTIONS" ? undefined : JSON.stringify(body);
  if (text !== undefined && !noLength) h["Content-Length"] = String(Buffer.byteLength(text));
  return worker.fetch(new Request(`https://gm.test${path}`, { method, headers: h, body: text }), env, ctx);
}
const jsonOf = async (r) => [r.status, await r.json()];

const SNAP = { schema: 1, built_at: "2026-12-01T00:20:00-08:00",
  teams: { Marcus: { odds: { title: 41 } }, Tyler: {}, Dana: {}, Jordan: {} } };

async function invite(manager, code = "K7Q2-M9XA-3PD8", expires = Math.floor(Date.now() / 1000) + 3600) {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", expires);
  return code;
}

async function signUp(manager = "Marcus", pass = "correct horse battery", code0 = undefined) {
  const code = await invite(manager, code0);
  const salt = newSalt();
  const { token, key } = await deriveKeys(pass, salt, ITER);
  const [s, b] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: token }));
  assert.equal(s, 200, JSON.stringify(b));
  return { token, key, salt };
}

// ------------------------------------------------------------------ origin (no CORS)

test("only the Worker's own page may call it: the hub and every other site are refused", async () => {
  for (const origin of ["https://nickrolen.github.io", "https://evil.example", "null"]) {
    const [s, b] = await jsonOf(await call("/salt", { manager: "Marcus" }, { origin }));
    assert.equal(s, 403); assert.match(b.error, /origin/);
    const r = await call("/health", null, { method: "OPTIONS", origin });
    assert.equal(r.status, 403);
    assert.equal(r.headers.get("Access-Control-Allow-Origin"), null);
  }
  const r = await call("/health", null, { method: "GET" });
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("Access-Control-Allow-Origin"), null);
  assert.equal(r.headers.get("X-Content-Type-Options"), "nosniff");
  assert.equal(r.headers.get("Cache-Control"), "no-store");
});

test("/config gives the page the managers and the hub's address", async () => {
  const [s, b] = await jsonOf(await call("/config", null, { method: "GET" }));
  assert.equal(s, 200);
  assert.deepEqual(b, { managers: ["Marcus", "Tyler", "Dana", "Jordan"], hub: HUB_URL });
});

// ------------------------------------------------------------------ the snapshot

test("the snapshot needs the upload token, every team, and no browser", async () => {
  const body = SNAP;
  let [s] = await jsonOf(await call("/snapshot", body, { origin: null }));
  assert.equal(s, 401);
  [s] = await jsonOf(await call("/snapshot", body, { origin: null, headers: { Authorization: "Bearer wrong" } }));
  assert.equal(s, 401);
  [s] = await jsonOf(await call("/snapshot", body, { headers: { Authorization: "Bearer up-test-token" } }));
  assert.equal(s, 403);                                   // from a browser page, even the hub
  let b;
  [s, b] = await jsonOf(await call("/snapshot", { ...SNAP, teams: { Marcus: {} } },
    { origin: null, headers: { Authorization: "Bearer up-test-token" } }));
  assert.equal(s, 400); assert.match(b.error, /Tyler, Dana, Jordan/);
  [s, b] = await jsonOf(await call("/snapshot", body, { origin: null, headers: { Authorization: "Bearer up-test-token" } }));
  assert.equal(s, 200); assert.equal(b.stored, SNAP.built_at);
  [s, b] = await jsonOf(await call("/health", null, { method: "GET" }));
  assert.equal(b.snapshot_built_at, SNAP.built_at);
  const big = { ...SNAP, pad: "x".repeat(LIMITS.snapshotBytes) };
  [s] = await jsonOf(await call("/snapshot", big, { origin: null, headers: { Authorization: "Bearer up-test-token" } }));
  assert.equal(s, 413);
  env.UPLOAD_TOKEN = undefined;                           // not configured: nothing gets in
  [s] = await jsonOf(await call("/snapshot", body, { origin: null, headers: { Authorization: "Bearer undefined" } }));
  assert.equal(s, 401);
});

// ------------------------------------------------------------------ invites and sign-in

test("an invite is single-use, for its manager only, and expires", async () => {
  const code = await invite("Marcus");
  const salt = newSalt();
  const { token } = await deriveKeys("correct horse battery", salt, ITER);
  let [s] = await jsonOf(await call("/claim", { manager: "Tyler", invite: code, salt, verifier: token }));
  assert.equal(s, 403);
  [s] = await jsonOf(await call("/claim", { manager: "Marcus", invite: "k7q2 m9xa 3pd8", salt, verifier: token }));
  assert.equal(s, 200);                                   // case and spacing don't matter
  [s] = await jsonOf(await call("/claim", { manager: "Marcus", invite: code, salt, verifier: token }));
  assert.equal(s, 403);                                   // used
  const old = await invite("Dana", "AAAA-BBBB-CCCC", Math.floor(Date.now() / 1000) - 1);
  [s] = await jsonOf(await call("/claim", { manager: "Dana", invite: old, salt, verifier: token }));
  assert.equal(s, 403);                                   // expired
  [s] = await jsonOf(await call("/claim", { manager: "Nobody", invite: code, salt, verifier: token }));
  assert.equal(s, 400);
  const [s2, b2] = await jsonOf(await call("/salt", { manager: "Marcus" }));
  assert.equal(s2, 200); assert.equal(b2.salt, salt);
  assert.equal((await call("/salt", { manager: "Tyler" })).status, 404);
  const acct = env.DB.raw.prepare("SELECT * FROM accounts WHERE manager = 'Marcus'").get();
  assert.notEqual(acct.verifier_hash, token);             // only a hash is kept
  assert.equal(acct.verifier_hash, await sha256(token));
});

test("ten wrong passphrases lock that address for an hour, not the manager everywhere", async () => {
  const { token } = await signUp();
  const { token: wrong } = await deriveKeys("wrong passphrase!", newSalt(), ITER);
  for (let i = 0; i < LIMITS.failuresBeforeLock; i++) {
    assert.equal((await call("/history", { manager: "Marcus", token: wrong }, { ip: "203.0.113.9" })).status, 401);
  }
  const [s, b] = await jsonOf(await call("/history", { manager: "Marcus", token }, { ip: "203.0.113.9" }));
  assert.equal(s, 429); assert.match(b.error, /hour/);
  // Marcus on his own phone (another address) is not locked out by someone else's guesses
  assert.equal((await call("/history", { manager: "Marcus", token }, { ip: "198.51.100.7" })).status, 200);
});

test("parallel guesses all count (one statement each)", async () => {
  await signUp();
  const { token: wrong } = await deriveKeys("wrong passphrase!", newSalt(), ITER);
  const rs = await Promise.all(Array.from({ length: 25 }, () =>
    call("/history", { manager: "Marcus", token: wrong }, { ip: "203.0.113.9" })));
  assert.ok(rs.every((r) => r.status === 401 || r.status === 429));
  // every guess was counted (25 for the manager), and the address is locked now
  assert.equal(env.DB.raw.prepare("SELECT failures FROM accounts").get().failures, 25);
  const { token } = await deriveKeys("correct horse battery",
    env.DB.raw.prepare("SELECT salt FROM accounts").get().salt, ITER);
  assert.equal((await call("/history", { manager: "Marcus", token }, { ip: "203.0.113.9" })).status, 429);
});

test("the per-manager backstop locks him everywhere after 200", async () => {
  const { token } = await signUp();
  const { token: wrong } = await deriveKeys("wrong passphrase!", newSalt(), ITER);
  for (let i = 0; i < LIMITS.managerFailuresBeforeLock; i++) {
    await call("/history", { manager: "Marcus", token: wrong }, { ip: `10.0.${Math.floor(i / 5)}.${i % 5}` });
  }
  assert.equal((await call("/history", { manager: "Marcus", token }, { ip: "198.51.100.7" })).status, 429);
});

test("a right passphrase clears the failures", async () => {
  const { token } = await signUp();
  const { token: wrong } = await deriveKeys("wrong passphrase!", newSalt(), ITER);
  for (let i = 0; i < 3; i++) await call("/history", { manager: "Marcus", token: wrong });
  assert.equal((await call("/history", { manager: "Marcus", token })).status, 200);
  assert.equal(env.DB.raw.prepare("SELECT failures FROM accounts").get().failures, 0);
});

// ------------------------------------------------------------------ history (encrypted)

test("turns are stored as ciphertext and come back for the browser to open", async () => {
  const { token, key } = await signUp();
  const u = await seal(key, "Should I claim Chet?");
  const a = await seal(key, "Not yet: here's why.", "assistant");
  let [s] = await jsonOf(await call("/store", { manager: "Marcus", token,
    turns: [{ role: "user", ...u }, { role: "assistant", ...a }] }));
  assert.equal(s, 200);
  const rows = env.DB.raw.prepare("SELECT * FROM messages").all();
  assert.ok(rows.every((r) => !r.ct.includes("Chet")));
  const [s2, b] = await jsonOf(await call("/history", { manager: "Marcus", token }));
  assert.equal(s2, 200);
  assert.deepEqual(await Promise.all(b.turns.map((t) => open(key, t.iv, t.ct, t.role))),
    ["Should I claim Chet?", "Not yet: here's why."]);
  [s] = await jsonOf(await call("/store", { manager: "Marcus", token, turns: [{ role: "system", ...u }] }));
  assert.equal(s, 400);
  // GP1: three turns at most (his question, the answer and a card); four is too many
  [s] = await jsonOf(await call("/store", { manager: "Marcus", token, turns: [u, u, u, u].map((x) => ({ role: "user", ...x })) }));
  assert.equal(s, 400);
  [s] = await jsonOf(await call("/store", { manager: "Marcus", token, turns: [{ role: "user", iv: "a b", ct: "x" }] }));
  assert.equal(s, 400);
  // Tyler can't read Marcus's history with Marcus's token
  [s] = await jsonOf(await call("/history", { manager: "Tyler", token }));
  assert.equal(s, 401);
});

test("a new invite and passphrase delete the old history and the old token", async () => {
  const first = await signUp();
  await call("/store", { manager: "Marcus", token: first.token, turns: [{ role: "user", ...(await seal(first.key, "hi")) }] });
  const code = await invite("Marcus", "NEWC-ODE1-2345");
  const salt = newSalt();
  const { token } = await deriveKeys("a brand new passphrase", salt, ITER);
  assert.equal((await call("/claim", { manager: "Marcus", invite: code, salt, verifier: token })).status, 200);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n, 0);
  assert.equal((await call("/history", { manager: "Marcus", token: first.token })).status, 401);
  assert.equal((await call("/history", { manager: "Marcus", token })).status, 200);
});

// ------------------------------------------------------------------ the chat

function sse(events) {
  const text = events.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
  return new ReadableStream({ start(c) {                 // in two chunks, split mid-event
    const b = new TextEncoder().encode(text);
    c.enqueue(b.slice(0, 37)); c.enqueue(b.slice(37)); c.close();
  } });
}

function fakeAnthropic(status = 200, events = null, errBody = null) {
  const seen = [];
  globalThis.fetch = async (url, init) => {
    seen.push({ url, init, body: JSON.parse(init.body) });
    if (status !== 200) return new Response(JSON.stringify(errBody), { status });
    return new Response(sse(events || [
      { type: "message_start", message: { usage: { input_tokens: 900, cache_read_input_tokens: 22000,
        cache_creation_input_tokens: 0, output_tokens: 1 } } },
      { type: "content_block_delta", delta: { type: "text_delta", text: "Claim " } },
      { type: "content_block_delta", delta: { type: "text_delta", text: "Duren." } },
      { type: "message_delta", usage: { output_tokens: 120 } },
      { type: "message_stop" }]), { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  return seen;
}

async function events(r) {
  const text = await r.text();
  return text.trim().split("\n\n").map((b) => {
    const [ev, data] = b.split("\n");
    return { event: ev.slice(7), data: JSON.parse(data.slice(6)) };
  });
}

async function withSnapshot() {
  await call("/snapshot", SNAP, { origin: null, headers: { Authorization: "Bearer up-test-token" } });
}

test("the chat streams the GM's answer and records the usage", async () => {
  const { token } = await signUp();
  await withSnapshot();
  const seen = fakeAnthropic();
  const r = await call("/chat", { manager: "Marcus", token, message: "Who should I add?",
    turns: [{ role: "user", text: "hi" }, { role: "assistant", text: "Hello." }] });
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("Content-Type"), "text/event-stream; charset=utf-8");
  assert.equal(r.headers.get("Access-Control-Allow-Origin"), null);
  const ev = await events(r);
  await Promise.all(waits);
  assert.equal(ev.filter((e) => e.event === "text").map((e) => e.data.t).join(""), "Claim Duren.");
  const done = ev.at(-1);
  assert.equal(done.event, "done");
  assert.deepEqual(done.data.usage, { input_tokens: 900, output_tokens: 120, cache_read: 22000, cache_write: 0 });
  assert.equal(done.data.cost_usd, cost("claude-sonnet-5-5", done.data.usage));
  // what went to Anthropic
  const req = seen[0];
  assert.equal(req.url, "https://api.anthropic.com/v1/messages");
  assert.equal(req.init.headers["x-api-key"], "sk-test-key");
  assert.equal(req.body.model, "claude-sonnet-5-5");
  assert.equal(req.body.stream, true);
  assert.deepEqual(req.body.thinking, { type: "adaptive" });
  assert.deepEqual(req.body.output_config, { effort: "medium" });
  assert.equal(req.body.max_tokens, LIMITS.maxTokens);
  assert.equal(req.body.system.length, 3);
  assert.deepEqual(req.body.system[1].cache_control, { type: "ephemeral" });
  assert.ok(req.body.system[1].text.includes('"built_at":"2026-12-01T00:20:00-08:00"'));
  assert.ok(req.body.system[2].text.startsWith("You work for Marcus."));
  assert.equal(req.body.system[0].cache_control, undefined);
  assert.deepEqual(req.body.messages, [{ role: "user", content: "hi" }, { role: "assistant", content: "Hello." },
    { role: "user", content: "Who should I add?" }]);
  // the usage row: one message, the tokens and the dollars; no text anywhere
  const u = env.DB.raw.prepare("SELECT * FROM usage").get();
  assert.equal(u.manager, "Marcus"); assert.equal(u.day, leagueDay()); assert.equal(u.messages, 1);
  assert.equal(u.output_tokens, 120); assert.equal(u.cache_read, 22000);
  assert.ok(Math.abs(u.cost_usd - done.data.cost_usd) < 1e-9);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n, 0);   // the browser stores, encrypted
});

test("the daily message cap, even for parallel requests", async () => {
  env.DAILY_MESSAGES = "2";
  const { token } = await signUp();
  await withSnapshot();
  fakeAnthropic();
  const rs = await Promise.all(Array.from({ length: 6 }, (_, i) => call("/chat", { manager: "Marcus", token, message: `q${i}` })));
  for (const r of rs) await r.text();
  await Promise.all(waits);
  assert.equal(rs.filter((r) => r.status === 200).length, 2);
  const [s, b] = await jsonOf(await call("/chat", { manager: "Marcus", token, message: "q9" }));
  assert.equal(s, 429); assert.match(b.error, /2 messages/);
  env.DAILY_MESSAGES = "lots";                            // malformed: falls back to 40, never off
  assert.equal((await call("/chat", { manager: "Marcus", token, message: "q10" })).status, 200);
});

test("each manager's monthly budget", async () => {
  const { token } = await signUp();
  await withSnapshot();
  fakeAnthropic();
  env.DB.raw.prepare("INSERT INTO usage (manager, day, messages, cost_usd) VALUES ('Marcus', ?, 3, 10.01)")
    .run(leagueDay());
  const [s, b] = await jsonOf(await call("/chat", { manager: "Marcus", token, message: "hi" }));
  assert.equal(s, 429); assert.match(b.error, /month/);
});

test("a body with no Content-Length is refused before it's read", async () => {
  const r = await call("/salt", { manager: "Marcus" }, { noLength: true });
  assert.equal(r.status, 411);
});

test("two claims of one invite at once: exactly one wins", async () => {
  const code = await invite("Marcus");
  const mk = async () => { const salt = newSalt(); const { token } = await deriveKeys("correct horse battery", salt, ITER);
    return call("/claim", { manager: "Marcus", invite: code, salt, verifier: token }); };
  const rs = await Promise.all([mk(), mk()]);
  assert.deepEqual(rs.map((r) => r.status).sort(), [200, 403]);
});

test("a stored turn won't open under another role or manager", async () => {
  const { key } = await signUp();
  const box = await seal(key, "my plan", "user", "Marcus");
  assert.equal(await open(key, box.iv, box.ct, "user", "Marcus"), "my plan");
  await assert.rejects(open(key, box.iv, box.ct, "assistant", "Marcus"));
  await assert.rejects(open(key, box.iv, box.ct, "user", "Tyler"));
});

test("no snapshot yet, an empty or long message, a stranger", async () => {
  const { token } = await signUp();
  let [s, b] = await jsonOf(await call("/chat", { manager: "Marcus", token, message: "hi" }));
  assert.equal(s, 503); assert.match(b.error, /snapshot/);
  await withSnapshot();
  [s] = await jsonOf(await call("/chat", { manager: "Marcus", token, message: "   " }));
  assert.equal(s, 400);
  [s] = await jsonOf(await call("/chat", { manager: "Marcus", token, message: "x".repeat(LIMITS.messageChars + 1) }));
  assert.equal(s, 400);
  [s] = await jsonOf(await call("/chat", { manager: "Tyler", token: "x".repeat(43), message: "hi" }));
  assert.equal(s, 401);
});

test("an Anthropic failure says what kind, never its body; out of credit is plain", async () => {
  const { token } = await signUp();
  await withSnapshot();
  fakeAnthropic(400, null, { error: { type: "billing_error", message: "secret detail sk-test-key" } });
  let [s, b] = await jsonOf(await call("/chat", { manager: "Marcus", token, message: "hi" }));
  assert.equal(s, 502); assert.equal(b.error, "the GM is out of credit this month");
  fakeAnthropic(529, null, { error: { type: "overloaded_error", message: "busy" } });
  [s, b] = await jsonOf(await call("/chat", { manager: "Marcus", token, message: "hi" }));
  assert.equal(s, 503); assert.ok(!JSON.stringify(b).includes("busy"));
});

test("a stream that breaks ends with an error event, and the usage is still recorded", async () => {
  const { token } = await signUp();
  await withSnapshot();
  fakeAnthropic(200, [{ type: "message_start", message: { usage: { input_tokens: 10, output_tokens: 1 } } },
    { type: "content_block_delta", delta: { type: "text_delta", text: "Par" } },
    { type: "error", error: { type: "overloaded_error" } }]);
  const ev = await events(await call("/chat", { manager: "Marcus", token, message: "hi" }));
  await Promise.all(waits);
  assert.equal(ev.at(-1).event, "error");
  assert.equal(env.DB.raw.prepare("SELECT input_tokens FROM usage").get().input_tokens, 10);
});

// ------------------------------------------------------------------ helpers

test("turns: alternate, start with the user, end before the new message, capped", () => {
  assert.deepEqual(cleanTurns([{ role: "assistant", text: "hello" }, { role: "user", text: "a" },
    { role: "user", text: "b" }, { role: "assistant", text: "c" }, { role: "user", text: "dangling" }]),
  [{ role: "user", content: "a\n\nb" }, { role: "assistant", content: "c" }]);
  const many = Array.from({ length: 50 }, (_, i) => ({ role: i % 2 ? "assistant" : "user", text: `t${i}` }));
  assert.equal(cleanTurns(many).length <= LIMITS.historyTurns, true);
  assert.throws(() => cleanTurns([{ role: "system", text: "x" }]));
  assert.throws(() => cleanTurns("nope"));
});

test("the passphrase crypto: same inputs, same keys; anything else can't open", async () => {
  const salt = newSalt();
  const a = await deriveKeys("correct horse battery", salt, ITER);
  const b = await deriveKeys("correct horse battery", salt, ITER);
  const c = await deriveKeys("correct horse battery", newSalt(), ITER);
  assert.equal(a.token, b.token); assert.notEqual(a.token, c.token);
  const box = await seal(a.key, "secret plan");
  assert.equal(await open(b.key, box.iv, box.ct), "secret plan");
  await assert.rejects(deriveKeys("eleven char", salt, ITER));   // 12 characters or more
  await assert.rejects(open(c.key, box.iv, box.ct));
  await assert.rejects(deriveKeys("short", salt, ITER));
});

test("cost: Sonnet 5.5's prices", () => {
  assert.equal(cost("claude-sonnet-5-5", { input_tokens: 1e6, output_tokens: 1e6, cache_read: 1e6, cache_write: 1e6 }),
    2 + 10 + 0.1 + 2.5);
  assert.equal(cost("unknown-model", { input_tokens: 1 }), null);
});

test("the token matches scripts/gm_chat_try.py's (the same test vector)", async () => {
  const { token } = await deriveKeys("correct horse battery", "AAAAAAAAAAAAAAAAAAAAAA", 1000);
  assert.equal(token, "etnQ0OT2OIRr4mwXg16Kq_ooC-jQ-Pvr2xqzgyUPoJs");
  assert.equal(await sha256(normInvite("k7q2-m9xa-3pd8")), await sha256("K7Q2M9XA3PD8"));
});


test("thinking first: a status event, the thoughts never sent, then the answer", async () => {
  const { token } = await signUp();
  await withSnapshot();
  fakeAnthropic(200, [
    { type: "message_start", message: { usage: { input_tokens: 50, output_tokens: 1 } } },
    { type: "content_block_start", index: 0, content_block: { type: "thinking", thinking: "" } },
    { type: "content_block_delta", index: 0, delta: { type: "thinking_delta", thinking: "secret reasoning" } },
    { type: "content_block_stop", index: 0 },
    { type: "content_block_start", index: 1, content_block: { type: "text", text: "" } },
    { type: "content_block_delta", index: 1, delta: { type: "text_delta", text: "Add LeBron." } },
    { type: "message_delta", delta: { stop_reason: "end_turn" }, usage: { output_tokens: 400 } }]);
  const r = await call("/chat", { manager: "Marcus", token, message: "hi" });
  const raw = await r.clone().text();
  const ev = await events(r);
  await Promise.all(waits);
  assert.ok(!raw.includes("secret reasoning"));
  assert.deepEqual(ev.map((e) => e.event), ["status", "text", "done"]);
  assert.equal(ev.at(-1).data.stop_reason, "end_turn");
});

test("all thinking and no answer (max_tokens) is an error, not a blank", async () => {
  const { token } = await signUp();
  await withSnapshot();
  fakeAnthropic(200, [
    { type: "message_start", message: { usage: { input_tokens: 50, output_tokens: 1 } } },
    { type: "content_block_start", index: 0, content_block: { type: "thinking", thinking: "" } },
    { type: "message_delta", delta: { stop_reason: "max_tokens" }, usage: { output_tokens: 8000 } }]);
  const ev = await events(await call("/chat", { manager: "Marcus", token, message: "hi" }));
  await Promise.all(waits);
  assert.equal(ev.at(-1).event, "error");
  assert.match(ev.at(-1).data.error, /ran out of room/);
});

test("the commissioner's own GM knows the rules' \"ask Nick\" means him", async () => {
  const { managerBlock } = await import("../src/prompt.js");
  assert.match(managerBlock("Nick", "2026-12-01", "Nick"), /commissioner/);
  assert.doesNotMatch(managerBlock("Hayden", "2026-12-01", "Nick"), /commissioner/);
  // GM5: the commissioner is the Worker's COMMISSIONER, never a default name
  assert.doesNotMatch(managerBlock("Nick", "2026-12-01"), /commissioner/);
});

// ------------------------------------------------------------------ the chat page's routes (12-02)

test("the page's claim sends no manager: the invite says whose it is", async () => {
  const code = await invite("Tyler", "PAGE-CODE-0001");
  const salt = newSalt();
  const { token } = await deriveKeys("tyler's long passphrase", salt, ITER);
  const [s, b] = await jsonOf(await call("/claim", { invite: code, salt, verifier: token }));
  assert.equal(s, 200); assert.deepEqual(b, { ok: true, manager: "Tyler" });
  assert.equal((await call("/history", { manager: "Tyler", token })).status, 200);
  const [s2] = await jsonOf(await call("/claim", { invite: code, salt, verifier: token }));
  assert.equal(s2, 403);                                   // used
  const [s3] = await jsonOf(await call("/claim", { manager: "Nobody", invite: "PAGE-CODE-0002", salt, verifier: token }));
  assert.equal(s3, 400);
});

test("an invite for someone no longer a manager is refused", async () => {
  const code = await invite("Ghost", "GHST-CODE-0001");
  const salt = newSalt();
  const { token } = await deriveKeys("a long enough passphrase", salt, ITER);
  const [s] = await jsonOf(await call("/claim", { invite: code, salt, verifier: token }));
  assert.equal(s, 403);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM accounts").get().n, 0);
});

test("/history also gives today's count, the run and his starter questions", async () => {
  const { token } = await signUp();
  let [s, b] = await jsonOf(await call("/history", { manager: "Marcus", token }));
  assert.equal(s, 200);
  assert.deepEqual(b.today, { messages: 0, cap: 40 });
  assert.equal(b.run, null);                               // no snapshot yet: the page still works
  assert.equal(b.manager, "Marcus");
  assert.equal(b.starters[2], "Which weeks matter most for my title odds?");
  await call("/snapshot", { ...SNAP, run: { label: "the 12:05 AM Pacific run on Wed 12-02" },
    stakes: { teams: { Marcus: { weeks: { 7: { leverage: 0.08, opponent: "Jordan" }, 9: { leverage: 0.237, opponent: "Tyler" },
      12: { leverage: 0.21, opponent: "Tyler" } } } } } },
  { origin: null, headers: { Authorization: "Bearer up-test-token" } });
  env.DB.raw.prepare("INSERT INTO usage (manager, day, messages) VALUES (?, ?, 12)").run("Marcus", leagueDay());
  [s, b] = await jsonOf(await call("/history", { manager: "Marcus", token }));
  assert.deepEqual(b.today, { messages: 12, cap: 40 });
  assert.equal(b.run, "the 12:05 AM Pacific run on Wed 12-02");
  assert.deepEqual(b.starters, ["Where are my title odds decided?", "What's my best move this week?",
    "How do I beat Tyler in week 9?"]);
});

test("starters: the biggest week with an opponent; nothing usable falls back", () => {
  assert.equal(starters(null, "Marcus")[2], "Which weeks matter most for my title odds?");
  assert.equal(starters({ stakes: { teams: { Marcus: { weeks: { 8: { leverage: 0.3 } } } } } }, "Marcus")[2],
    "Which weeks matter most for my title odds?");               // no opponent: not named
  assert.equal(starters({ stakes: { teams: { Marcus: { weeks: { 8: { leverage: 0.1, opponent: "Dana" },
    10: { leverage: "x", opponent: "Tyler" } } } } } }, "Marcus")[2], "How do I beat Dana in week 8?");
});

test("/clear deletes his turns only, and needs his token", async () => {
  const m = await signUp();
  const t = await signUp("Tyler", "tyler passphrase long", "TYLR-CODE-0001");
  await call("/store", { manager: "Marcus", token: m.token, turns: [{ role: "user", ...(await seal(m.key, "mine")) }] });
  await call("/store", { manager: "Tyler", token: t.token,
    turns: [{ role: "user", ...(await seal(t.key, "his", "user", "Tyler")) }] });
  assert.equal((await call("/clear", { manager: "Marcus", token: t.token })).status, 401);
  const [s, b] = await jsonOf(await call("/clear", { manager: "Marcus", token: m.token }));
  assert.equal(s, 200); assert.deepEqual(b, { cleared: true });
  assert.deepEqual(env.DB.raw.prepare("SELECT manager FROM messages").all().map((r) => r.manager), ["Tyler"]);
});
