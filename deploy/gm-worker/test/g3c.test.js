// G3c (claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_2026-12-07.md): the commissioner's queued window moves through his
// GM. propose_queue in his tool list only, live whatever MOVES_LIVE says; normQueue checks the shape only (the engine
// checks the rest: gm_moves.check -> move_ledger.make_queue, tests/test_g3c_queue.py); GM4's check job (ask.yml with the
// id only), his Confirm while moves are off, entry.yml's apply (the id only), the callback's applied or refused; a
// queue receipt is never in any GM's pending list and never another manager's; his queue (POST /journal's "queue")
// reaches only his block; another manager's forged call is refused; the card's pure parts.
// Made-up league (Marcus, Tyler, Dana, Jordan; Marcus is the commissioner here). node --test; node:sqlite plays D1.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, buildRequest, pendingReceipts, queueFor } from "../src/index.js";
import { CODE_RE, VALID_S } from "../src/moves.js";
import { normQueue, QueueRefused, QUEUE_DEF, QUEUE_RULES, queueKey, queueText, checkQueuePush } from "../src/queue.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { moveCardView, outcomeOf, moveCardText, moveBody, isQueue, queuedText } from "../public/moves.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const M0005 = readFileSync(new URL("../migrations/0005_moves.sql", import.meta.url), "utf8");
const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];
const CHAT = "AAAAAAAAAAAAAAAAAAAAAA";

function d1(schema = SCHEMA) {
  const db = new DatabaseSync(":memory:");
  db.exec(schema);
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a),
    first: async () => db.prepare(sql).get(...args) ?? null,
    all: async () => ({ results: db.prepare(sql).all(...args) }),
    run: async () => { const r = db.prepare(sql).run(...args); return { success: true, meta: { changes: r.changes } }; },
    _run: () => db.prepare(sql).run(...args),
  });
  return { raw: db, prepare: (sql) => stmt(sql), batch: async (stmts) => {
    db.exec("BEGIN");
    try { for (const s of stmts) s._run(); db.exec("COMMIT"); } catch (e) { db.exec("ROLLBACK"); throw e; }
    return stmts.map(() => ({ success: true }));
  } };
}
function kv() {
  const m = new Map();
  return { put: async (k, v, o = {}) => { m.set(k, { v, meta: o.metadata ?? null }); },
    get: async (k) => (m.has(k) ? m.get(k).v : null),
    getWithMetadata: async (k) => (m.has(k) ? { value: m.get(k).v, metadata: m.get(k).meta } : { value: null, metadata: null }) };
}

let env, waits;
const ctx = { waitUntil: (p) => waits.push(p) };
beforeEach(() => {
  env = { DB: d1(), KV: kv(), MANAGERS: MGRS.join(","), MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40",
    DAILY_PRICINGS: "3", ANTHROPIC_API_KEY: "sk-test-key", UPLOAD_TOKEN: "up-test-token",
    GITHUB_DISPATCH_TOKEN: "ghp-test-dispatch", GITHUB_REPO: "nickrolen/newsletter-state", GITHUB_WORKFLOW: "ask.yml",
    GITHUB_MOVE_WORKFLOW: "entry.yml", GITHUB_REF: "main", MOVES_LIVE: "false", COMMISSIONER: "Marcus" };
  waits = [];
});

async function call(path, body, { origin = "https://gm.test", headers = {}, method = "POST" } = {}) {
  const h = { "Content-Type": "application/json", "CF-Connecting-IP": "198.51.100.7", ...headers };
  if (origin) h.Origin = origin;
  const text = method === "GET" ? undefined : JSON.stringify(body);
  if (text !== undefined) h["Content-Length"] = String(Buffer.byteLength(text));
  return worker.fetch(new Request(`https://gm.test${path}`, { method, headers: h, body: text }), env, ctx);
}
const jsonOf = async (r) => [r.status, await r.json()];
const runner = { origin: null, headers: { Authorization: "Bearer up-test-token" } };
const getJob = (id, o = runner) => call(`/move_job/${id}`, null, { ...o, method: "GET" });
const post = (path, b, o = runner) => call(path, b, o);

const tokens = {};
async function signUp(manager = "Marcus") {
  const code = `K7Q2-M9XA-${manager.slice(0, 4).toUpperCase().padEnd(4, "X")}`;
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const { token } = await deriveKeys("correct horse battery " + manager, salt, 1000);
  const [s] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: token }));
  assert.equal(s, 200);
  tokens[manager] = token;
  return token;
}
const SNAP = { schema: 1, built_at: "2026-12-07T06:04:00-08:00", run: { id: "gh-1-1", label: "the 6:04 AM run" },
  league: { week: 7, move: { kind: "chat", effective: "2026-12-14", budget_week: 7, weeks: [8, 9] } },
  ledger: { last_entry: 40, gm_receipts: [] }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } };
async function withSnapshot(snap = SNAP) {
  const [s] = await jsonOf(await call("/snapshot", snap, runner));
  assert.equal(s, 200);
}

function fakeNet({ github = 204, rounds = [] } = {}) {
  const seen = { github: [], anthropic: [], rounds, base: 0 };
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith("https://api.github.com/")) {
      seen.github.push({ url: String(url), body: JSON.parse(init.body) });
      const st = typeof github === "function" ? github() : github;
      return new Response(st === 204 ? null : JSON.stringify({ message: "secret detail" }), { status: st });
    }
    const body = JSON.parse(init.body);
    seen.anthropic.push(structuredClone(body));
    const rs = seen.rounds;
    const ev = rs[Math.min(seen.anthropic.length - 1 - seen.base, rs.length - 1)] || [];
    return new Response(sse(ev), { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  return seen;
}
function sse(events) {
  const text = events.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
  return new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(text)); c.close(); } });
}
const start = { type: "message_start", message: { usage: { input_tokens: 5, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, output_tokens: 1 } } };
const toolUse = (i, id, name, input) => [{ type: "content_block_start", index: i, content_block: { type: "tool_use", id, name, input: {} } },
  { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input) } },
  { type: "content_block_stop", index: i }];
const textBlock = (i, t) => [{ type: "content_block_start", index: i, content_block: { type: "text", text: "" } },
  { type: "content_block_delta", index: i, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: i }];
const end = (reason) => [{ type: "message_delta", delta: { stop_reason: reason }, usage: { output_tokens: 3 } }, { type: "message_stop" }];
async function events(r) {
  const text = await r.text();
  return text.trim().split("\n\n").map((b) => { const [e, d] = b.split("\n"); return { event: e.slice(7), data: JSON.parse(d.slice(6)) }; });
}
const row = (id) => env.DB.raw.prepare("SELECT * FROM moves WHERE id = ?").get(id);
const status = async (m) => jsonOf(await call("/move_status", { manager: m, token: tokens[m] }));
const confirm = async (m, id) => jsonOf(await call("/move_confirm", { manager: m, token: tokens[m], move: id }));
const queueRounds = (move) => [[start, ...toolUse(0, "q1", "propose_queue", { move, why: "he asked" }), ...end("tool_use")],
  [start, ...textBlock(0, "Checking it now."), ...end("end_turn")]];
async function queueIt(manager, move, seen) {
  const before = seen.anthropic.length;
  seen.rounds = queueRounds(move);
  seen.base = before;
  const r = await call("/chat", { manager, token: tokens[manager], chat_id: CHAT, message: "queue it", turns: [] });
  assert.equal(r.status, 200);
  const evs = await events(r);
  await Promise.all(waits);
  return { evs, mid: evs.find((e) => e.event === "move")?.data?.mid, sent: seen.anthropic.slice(before) };
}
// what the check job posts back for a queue (gm_moves.check_queue's shape; tests/test_g3c_queue.py pins the real one)
function checkedQueue(text, players, extra = {}) {
  return { verdict: "ok", kind: "queue", manager: "Marcus", text, body: text.replace(/^\w+ queue: /, ""),
    what: "queued for the Mon 12-14 window", post_body: "Marcus: queued window move", joins: "2026-12-14",
    claim_week: null, window_week: 8,
    when: "the bot makes it at the Mon 12-14 window · uses a week-8 add (2 left) · cancellable until it opens",
    adds: ["Free Agent One"], adds_left: 2, il_slot: [], players, warnings: [], checks: [], pending_seen: [],
    pending_skipped: [], checked_at: new Date().toISOString(),
    valid_until: new Date(Date.now() + VALID_S * 1000).toISOString(), ...extra };
}
async function runCheck(id, res) {
  const [s, j] = await jsonOf(await getJob(id));
  assert.equal(s, 200); assert.equal(j.purpose, "check");
  const [s2, b] = await jsonOf(await post("/move_checked", { job: id, verdict: res.verdict, result: res }));
  assert.equal(s2, 200, JSON.stringify(b));
  return j;
}
const QTEXT = "Marcus queue: +Free Agent One -Tyler Brook; if gone: +Free Agent Two";

// ------------------------------------------------------------------ the pure parts

test("normQueue: the commissioner's only; the grammar's shape; the rest is the engine's", () => {
  assert.deepEqual(normQueue("Marcus", "Marcus", "+Free Agent One -Tyler Brook; if gone: +Free Agent Two"),
    { kind: "queue", text: QTEXT });
  assert.deepEqual(normQueue("Marcus", "Marcus", "marcus queue:  +A   -B"), { kind: "queue", text: "Marcus queue: +A -B" });
  assert.deepEqual(normQueue("Marcus", "Marcus", "Marcus move: +A -B"), { kind: "queue", text: "Marcus queue: +A -B" });
  assert.deepEqual(normQueue("Marcus", "Marcus", "cancel q3"), { kind: "queue", text: "Marcus queue cancel: Q3" });
  assert.deepEqual(normQueue("Marcus", "Marcus", "Marcus queue cancel: Q 12"), { kind: "queue", text: "Marcus queue cancel: Q12" });
  assert.deepEqual(normQueue("Marcus", "Marcus", "+Chet Holmgren to IL"), { kind: "queue", text: "Marcus queue: +Chet Holmgren to IL" });
  for (const [m, t, why] of [["Tyler", "+A -B", /only the commissioner/], ["Marcus", "Tyler queue: +A", /only Marcus's own queue/],
    ["Marcus", "", /no move/], ["Marcus", "+A\n-B", /one line/], ["Marcus", "add A", /grammar/],
    ["Marcus", "+" + "x".repeat(300), /limited to 300/], ["Marcus", "+A <b>", /grammar/]]) {
    assert.throws(() => normQueue("Marcus", m, t), (e) => e instanceof QueueRefused && why.test(e.message), t);
  }
  assert.throws(() => normQueue(null, "Marcus", "+A"), QueueRefused);           // no commissioner: nobody
  assert.equal(QUEUE_DEF.name, "propose_queue");
  assert.deepEqual(QUEUE_DEF.input_schema.required, ["move", "why"]);
  assert.match(QUEUE_RULES, /first come, first served/);
  assert.match(QUEUE_RULES, /Never say it's queued until the card says so/);
});

test("the card: Queue this window move?, Queueing, Queued / Not queued; its outcome waits for the apply", () => {
  const card = { mid: "m", text: QTEXT };
  assert.ok(isQueue(QTEXT) && !isQueue("Marcus move: +A"));
  assert.equal(moveBody(QTEXT), "+Free Agent One -Tyler Brook; if gone: +Free Agent Two");
  assert.equal(moveBody("Marcus queue cancel: Q3"), "Cancel queued move Q3");
  const v = { id: "m", kind: "queue", text: QTEXT, state: "checked", expires: 2e9, when: "the bot makes it at the Mon 12-14 window", warnings: [] };
  let x = moveCardView(card, v, null, 1e9);
  assert.equal(x.head, "Queue this window move?"); assert.deepEqual(x.buttons, ["cancel", "confirm"]);
  assert.equal(x.line, "the bot makes it at the Mon 12-14 window");
  assert.equal(moveCardView({ mid: "c", text: "Marcus queue cancel: Q3" }, { ...v, text: "Marcus queue cancel: Q3" }, null, 1e9).head,
    "Cancel this queued move?");
  const conf = { ...v, state: "confirmed", code: "K7Q2", confirmed_ms: 1765145647000 };
  x = moveCardView(card, conf, null, 1e9);
  assert.equal(x.head, "Queueing"); assert.ok(x.spin);
  assert.equal(outcomeOf(card, conf), null);                                     // not stored until the apply settles it
  const ap = { ...conf, state: "applied" };
  x = moveCardView(card, ap, null, 1e9);
  assert.equal(x.head, "Queued for the window"); assert.equal(x.note, queuedText("K7Q2", QTEXT));
  assert.match(x.note, /^Queued: GM #K7Q2\. The bot makes it at the window/);
  const out = outcomeOf(card, ap);
  assert.deepEqual(out, { kind: "mdone", mid: "m", text: QTEXT, state: "queued", code: "K7Q2", at: 1765145647000 });
  assert.match(moveCardText(out), /^\[He queued it \(GM #K7Q2\): \+Free Agent One/);
  const ref = { ...conf, state: "refused", reason: "the Mon 12-14 window opened at 12:01 AM" };
  x = moveCardView(card, ref, null, 1e9);
  assert.equal(x.head, "Not queued"); assert.match(x.reason, /window opened/);
  assert.equal(outcomeOf(card, ref).state, "refused");
  assert.equal(moveCardView(card, { ...v, state: "refused", reason: "x" }, null, 1e9).head, "Not allowed");   // the check's
  assert.equal(moveCardText({ kind: "move", mid: "m", text: QTEXT }), "[Proposed a queued window move: +Free Agent One -Tyler Brook; if gone: +Free Agent Two]");
});

test("checkQueuePush / queueText: bad lines refused unquoted; his block's words", () => {
  assert.throws(() => checkQueuePush({ lines: "x" }), /bad queue lines/);
  assert.throws(() => checkQueuePush({ lines: ["a\nb"] }), /bad queue lines/);
  assert.match(queueText(null), /not pushed yet/);
  assert.match(queueText({ lines: [], built_at: null }), /none queued\.$/);
  assert.match(queueText({ lines: ["Q1: +A -B (the Mon 12-14 window)"], built_at: "t" }, ["Marcus queue: +C (GM #K7Q2)"]),
    /Q1: \+A -B[^]*Confirmed since, being written now: Marcus queue: \+C \(GM #K7Q2\)$/);
});

// ------------------------------------------------------------------ the flow, moves off

test("buildRequest: propose_queue for the commissioner only (beside his journal tool), whatever MOVES_LIVE says", () => {
  const msgs = [{ role: "user", content: "x" }];
  const a = buildRequest(env, "Marcus", "{}", msgs, "2026-12-07", { journal: "J" });
  const b = buildRequest(env, "Tyler", "{}", msgs, "2026-12-07", { journal: "J" });
  assert.ok(a.tools.some((t) => t.name === "propose_queue") && !a.tools.some((t) => t.name === "propose_move"));
  assert.ok(!b.tools.some((t) => t.name === "propose_queue"));
  env.MOVES_LIVE = "true";
  const c = buildRequest(env, "Tyler", "{}", msgs, "2026-12-07", {});
  assert.ok(!c.tools.some((t) => t.name === "propose_queue") && c.tools.some((t) => t.name === "propose_move"));
});

test("end to end with moves off: his queue is checked, confirmed, applied; no post; never another GM's", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet();
  const { mid, sent, evs } = await queueIt("Marcus", "+Free Agent One -Tyler Brook; if gone: +Free Agent Two", seen);
  assert.ok(mid && evs.find((e) => e.event === "move").data.kind === "queue");
  assert.ok(sent[0].tools.some((t) => t.name === "propose_queue"));
  assert.equal(row(mid).kind, "queue"); assert.equal(row(mid).state, "checking"); assert.equal(row(mid).text, QTEXT);
  // the check job: the id and the kind, never the move
  assert.deepEqual(seen.github.at(-1).body, { ref: "main", inputs: { job: mid, kind: "check" } });
  assert.ok(!JSON.stringify(seen.github).includes("Free Agent"));
  const job = await runCheck(mid, checkedQueue(QTEXT, ["Free Agent One", "Tyler Brook", "Free Agent Two"]));
  assert.equal(job.kind, "queue");
  let [s, st] = await status("Marcus");
  assert.equal(s, 200); assert.equal(st.live, false);
  assert.deepEqual(st.moves.map((m) => [m.kind, m.state]), [["queue", "checked"]]);
  assert.deepEqual(await status("Tyler"), [200, { live: false, moves: [] }]);
  // Tyler can't confirm it (moves are off for him, and it isn't his)
  assert.equal((await confirm("Tyler", mid))[0], 403);
  const [cs, cb] = await confirm("Marcus", mid);
  assert.equal(cs, 200, JSON.stringify(cb)); assert.match(cb.move.code, CODE_RE);
  assert.deepEqual(seen.github.at(-1).body, { ref: "main", inputs: { move: mid } });
  // it reserves nobody: never in any GM's pending list
  assert.deepEqual(await pendingReceipts(env, null), []);
  env.MOVES_LIVE = "true";
  const tyler = await queueIt("Tyler", "+X", seen);                              // Tyler's GM has no such tool
  assert.ok(!tyler.sent[0].tools.some((t) => t.name === "propose_queue"));
  assert.ok(!JSON.stringify(tyler.sent[0]).includes("Free Agent One"));
  assert.ok(!tyler.mid);
  env.MOVES_LIVE = "false";
  // the runner's catch-up has it; the apply's callback settles it
  const [rs, rb] = await jsonOf(await call("/move_receipts", null, { ...runner, method: "GET" }));
  assert.equal(rs, 200); assert.deepEqual(rb.receipts.map((r) => r.kind), ["queue"]);
  assert.deepEqual(await jsonOf(await post("/move_applied", { move: mid, verdict: "applied", entry_id: 1 })), [200, { stored: "applied" }]);
  [s, st] = await status("Marcus");
  assert.equal(st.moves[0].state, "applied"); assert.equal(row(mid).text, QTEXT);
  assert.equal(moveCardView({ mid, text: QTEXT }, st.moves[0], null).head, "Queued for the window");
});

test("a forged propose_queue from another manager is refused; so is a result that isn't his queue", async () => {
  await signUp("Tyler"); await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet();
  seen.rounds = queueRounds("+Free Agent One -Lee Fox");
  const r = await call("/chat", { manager: "Tyler", token: tokens.Tyler, chat_id: CHAT, message: "queue it", turns: [] });
  const evs = await events(r);
  await Promise.all(waits);
  assert.ok(!evs.some((e) => e.event === "move"));
  const tr = seen.anthropic.at(-1).messages.at(-1).content.find((c) => c.type === "tool_result");
  assert.equal(tr.content, "Not here: only the commissioner queues window moves."); assert.equal(tr.is_error, true);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) AS n FROM moves").get().n, 0);
  const { mid } = await queueIt("Marcus", "+Free Agent One -Tyler Brook", seen);
  await getJob(mid);
  const bad = checkedQueue("Marcus move: +Free Agent One -Tyler Brook", ["Free Agent One"]);
  assert.equal((await post("/move_checked", { job: mid, verdict: "ok", result: bad })).status, 400);   // a move, not his queue
  assert.equal(row(mid).state, "checking");
});

test("the apply's refusal: 'Not queued', final; the text kept (his record)", async () => {
  await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet();
  const { mid } = await queueIt("Marcus", "+Free Agent One -Tyler Brook", seen);
  await runCheck(mid, checkedQueue("Marcus queue: +Free Agent One -Tyler Brook", ["Free Agent One", "Tyler Brook"]));
  assert.equal((await confirm("Marcus", mid))[0], 200);
  assert.deepEqual(await jsonOf(await post("/move_applied", { move: mid, verdict: "refused", reason: "the window opened" })),
    [200, { stored: "refused" }]);
  assert.equal(row(mid).state, "refused"); assert.equal(row(mid).text, "Marcus queue: +Free Agent One -Tyler Brook");
  assert.deepEqual(await jsonOf(await post("/move_applied", { move: mid, verdict: "applied" })), [200, { stored: "refused" }]);
  const [, st] = await status("Marcus");
  assert.equal(moveCardView({ mid, text: row(mid).text }, st.moves[0], null).head, "Not queued");
});

test("his queue rides the journal push to its own key and reaches his block only", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  const q = { lines: ["Q1: +Free Agent One -Tyler Brook (the Mon 12-14 window; queued Sun 12-13 9:05 PM)"], built_at: "2026-12-13T21:06:00-08:00" };
  const [s, b] = await jsonOf(await call("/journal", { schema: 1, manager: "Marcus", lines: [], built_at: q.built_at, queue: q }, runner));
  assert.equal(s, 200); assert.equal(b.queue, 1);
  assert.deepEqual(JSON.parse(await env.KV.get(queueKey("Marcus"))), q);
  assert.equal((await call("/journal", { schema: 1, manager: "Marcus", lines: [], queue: { lines: ["a\u0001"] } }, runner)).status, 400);
  const his = await queueFor(env, "Marcus");
  assert.ok(his.startsWith(QUEUE_RULES) && his.includes(q.lines[0]));
  assert.equal(await queueFor(env, "Tyler"), "");
  await withSnapshot();
  const seen = fakeNet({ rounds: [[start, ...textBlock(0, "ok"), ...end("end_turn")]] });
  for (const m of ["Marcus", "Tyler"]) {
    const r = await call("/chat", { manager: m, token: tokens[m], chat_id: CHAT, message: "hi", turns: [] });
    await events(r);
  }
  const [mreq, treq] = seen.anthropic;
  assert.ok(mreq.system[2].text.includes(q.lines[0]) && !mreq.system[0].text.includes("Q1:") && !mreq.system[1].text.includes("Q1:"));
  assert.ok(!JSON.stringify(treq).includes("Q1:") && !JSON.stringify(treq).includes("queued window moves"));
});
