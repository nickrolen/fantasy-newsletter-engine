// GP1 (claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md): the GM prices moves. The propose_price tool, the
// pricing routes (/price, /price_status, /price_ack; the runner's /price_job and /price_result), the
// counter, refunds and timeouts, the plain text's deletion, the GM's read (not one of the day's
// messages), the 0004 migration, and the page's pure parts (public/pricing.js). Made-up league (Marcus,
// Tyler, Dana, Jordan). node --test; node:sqlite plays D1; GitHub and Anthropic are fake fetches.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, leagueDay } from "../src/index.js";
import { normMoves, whenLabel, dispatchRequest, readMessage, MovesRefused, PRICE_TIMEOUT_S, RESULT_TTL_S, PROPOSE_DEF } from "../src/pricing.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { CARD, cardTurn, parseCard, cardText, moveParts, partsLine, whenOfResult, resultCard, refusalReason, counterText, clean } from "../public/pricing.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const M0004 = readFileSync(new URL("../migrations/0004_pricing.sql", import.meta.url), "utf8");
const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];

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
    GITHUB_REF: "main" };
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
const getJob = (id, o = runner) => call(`/price_job/${id}`, null, { ...o, method: "GET" });
const postResult = (b, o = runner) => call("/price_result", b, o);

async function signUp(manager = "Marcus", code = "K7Q2-M9XA-3PD8") {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const { token } = await deriveKeys("correct horse battery " + manager, salt, 1000);
  const [s] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: token }));
  assert.equal(s, 200);
  return token;
}
const SNAP = { schema: 1, built_at: "2026-12-03T06:04:00-08:00", run: { id: "gh-1-1", label: "the 6:04 AM run" },
  league: { week: 7, move: { kind: "monday", effective: "2026-12-14", budget_week: 8, weeks: [8, 9] },
    weeks: { "7": ["2026-11-30", "2026-12-13"], "8": ["2026-12-14", "2026-12-20"], "9": ["2026-12-21", "2026-12-27"] } },
  teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } };
async function withSnapshot(snap = SNAP) {
  const [s] = await jsonOf(await call("/snapshot", snap, runner));
  assert.equal(s, 200);
}

// GitHub and Anthropic, faked. github: a status (or a function of the request); rounds: Anthropic's turns.
function fakeNet({ github = 204, rounds = [], ghHeaders = {} } = {}) {
  const seen = { github: [], anthropic: [] };
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith("https://api.github.com/")) {
      seen.github.push({ url: String(url), init: { ...init, body: JSON.parse(init.body) } });
      const st = typeof github === "function" ? github() : github;
      return new Response(st === 204 ? null : JSON.stringify({ message: "secret detail" }), { status: st, headers: ghHeaders });
    }
    const body = JSON.parse(init.body);
    seen.anthropic.push(structuredClone(body));
    const ev = rounds[Math.min(seen.anthropic.length - 1, rounds.length - 1)] || [];
    return new Response(sse(ev), { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  return seen;
}
function sse(events) {
  const text = events.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
  return new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(text)); c.close(); } });
}
const start = (inp) => ({ type: "message_start", message: { usage: { input_tokens: inp, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, output_tokens: 1 } } });
const toolUse = (i, id, name, input) => [{ type: "content_block_start", index: i, content_block: { type: "tool_use", id, name, input: {} } },
  { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input) } },
  { type: "content_block_stop", index: i }];
const textBlock = (i, t) => [{ type: "content_block_start", index: i, content_block: { type: "text", text: "" } },
  { type: "content_block_delta", index: i, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: i }];
const end = (reason, out = 5) => [{ type: "message_delta", delta: { stop_reason: reason }, usage: { output_tokens: out } }, { type: "message_stop" }];
async function events(r) {
  const text = await r.text();
  return text.trim().split("\n\n").map((b) => { const [e, d] = b.split("\n"); return { event: e.slice(7), data: JSON.parse(d.slice(6)) }; });
}
const usage = (m = "Marcus") => env.DB.raw.prepare("SELECT * FROM usage WHERE manager = ? AND day = ?").get(m, leagueDay()) || {};
const job = (id) => env.DB.raw.prepare("SELECT * FROM price_jobs WHERE id = ?").get(id);
const CHAT = "AAAAAAAAAAAAAAAAAAAAAA";

async function startPricing(token, moves = "Marcus: +Jalen Okoro -Marcus Vance", extra = {}) {
  const r = await call("/price", { manager: "Marcus", token, chat_id: CHAT, moves, pid: "PPPPPPPPPPPPPPPPPPPPPP", ...extra });
  return jsonOf(r);
}

// ------------------------------------------------------------------ the pure parts

test("normMoves: his own moves only, his name first, the grammar's shape", () => {
  assert.equal(normMoves(MGRS, "Marcus", "+Jalen Okoro -Marcus Vance"), "Marcus: +Jalen Okoro -Marcus Vance");
  assert.equal(normMoves(MGRS, "Marcus", "marcus:  +A  -B ; +C to IL claim"), "Marcus: +A -B ; +C to IL claim");
  assert.equal(normMoves(MGRS, "Marcus", "Price: Marcus: hold Theo Banks; +Nikola Jokić -Ausar Thompson"),
    "Marcus: hold Theo Banks; +Nikola Jokić -Ausar Thompson");
  assert.equal(normMoves(MGRS, "Marcus", "Marcus: +Nickeil Alexander-Walker IL+Theo Banks; weeks 8-10"),
    "Marcus: +Nickeil Alexander-Walker IL+Theo Banks; weeks 8-10");
  for (const [text, why] of [["Tyler: +A -B", /only Marcus's own/], ["+A -B; Dana: +C -D", /only Marcus's own/],
    ["", /no moves/], [null, /no moves/], ["Marcus: +A\n-B", /one line/], ["Bob: +A -B", /start with his name/],
    ["Marcus: trade A for B", /adds a player|grammar/], ["Marcus: +A <b>", /grammar/], ["Marcus: +A;; -B", /empty step/],
    ["Marcus: " + "+A ".repeat(200), /limited/]]) {
    assert.throws(() => normMoves(MGRS, "Marcus", text), (e) => e instanceof MovesRefused && why.test(e.message), String(text));
  }
});

test("whenLabel: the window or the claim's Monday, and the add's week", () => {
  assert.equal(whenLabel(SNAP, "Marcus: +A -B"), "Mon 12-14 window · week 8 add");
  const wk7 = { league: { move: { kind: "monday", effective: "2026-11-30", budget_week: 7 }, weeks: SNAP.league.weeks } };
  assert.equal(whenLabel(wk7, "Marcus: +A -B claim"), "Chat claim · joins Mon 12-14 · week 7 add");
  const chat = { league: { move: { kind: "chat", effective: "2026-12-14", budget_week: 7 } } };
  assert.equal(whenLabel(chat, "Marcus: +A -B"), "Chat claim · joins Mon 12-14 · week 7 add");
  assert.equal(whenLabel(null, "x"), "");
});

test("the dispatch carries ONLY the job id: no moves, no manager", () => {
  const d = dispatchRequest(env, "JJJJJJJJJJJJJJJJJJJJJJ");
  assert.equal(d.url, "https://api.github.com/repos/nickrolen/newsletter-state/actions/workflows/ask.yml/dispatches");
  assert.deepEqual(JSON.parse(d.init.body), { ref: "main", inputs: { job: "JJJJJJJJJJJJJJJJJJJJJJ" } });
  assert.equal(d.init.headers.Authorization, "Bearer ghp-test-dispatch");
});

test("the dispatch token is a Worker secret: never in wrangler.toml or the code", () => {
  const toml = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8");
  assert.ok(!/GITHUB_DISPATCH_TOKEN\s*=/.test(toml), "a value in wrangler.toml");
  assert.match(toml, /^DAILY_PRICINGS = "3"/m);
  for (const f of ["src/index.js", "src/pricing.js", "src/tools.js", "src/prompt.js"]) {
    const js = readFileSync(new URL(`../${f}`, import.meta.url), "utf8");
    for (const m of js.matchAll(/GITHUB_DISPATCH_TOKEN/g)) {
      assert.equal(js.slice(m.index - 4, m.index), "env.", `${f}: GITHUB_DISPATCH_TOKEN outside env`);
    }
    assert.ok(!/ghp_|github_pat_/.test(js), f);
  }
});

test("the propose tool's text is constant (the tools are in the cached prefix) and names no number", () => {
  assert.equal(PROPOSE_DEF.name, "propose_price");
  assert.deepEqual(PROPOSE_DEF.input_schema.required, ["moves", "why"]);
  assert.ok(!/\d of \d/.test(JSON.stringify(PROPOSE_DEF)));
});

// ------------------------------------------------------------------ propose_price in the loop

test("propose_price draws a confirm card (an event), counts as no lookup and no pricing", async () => {
  const token = await signUp();
  await withSnapshot();
  const seen = fakeNet({ rounds: [
    [start(10), ...textBlock(0, "Okoro isn't in your Advice."), ...toolUse(1, "p1", "propose_price",
      { moves: "+Jalen Okoro -Marcus Vance", why: "not in his Advice" }), ...end("tool_use")],
    [start(10), ...textBlock(0, "Tap Price it if you want the numbers."), ...end("end_turn")]] });
  const ev = await events(await call("/chat", { manager: "Marcus", token, message: "What if Okoro for Vance?" }));
  await Promise.all(waits);
  const p = ev.find((e) => e.event === "propose");
  assert.ok(p, JSON.stringify(ev));
  assert.equal(p.data.moves, "Marcus: +Jalen Okoro -Marcus Vance");
  assert.equal(p.data.when, "Mon 12-14 window · week 8 add");
  assert.match(p.data.pid, /^[A-Za-z0-9_-]{22}$/);
  assert.equal(p.data.left, 3);
  assert.ok(!ev.some((e) => e.event === "status" && e.data.lookup), "no 'Looking up' for a proposal");
  const back = seen.anthropic[1].messages.at(-1).content[0];
  assert.equal(back.tool_use_id, "p1"); assert.ok(!back.is_error);
  assert.match(back.content, /confirm card is on his screen/);
  assert.equal(seen.github.length, 0, "a proposal never dispatches");
  const u = usage();
  assert.equal(u.messages, 1); assert.equal(u.lookups, 0); assert.equal(u.pricings, 0);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM price_jobs").get().n, 0);
  // the manager block says how many are left (not cached), the tools list is the same as ever
  assert.match(seen.anthropic[0].system[2].text, /Pricings he has left today: 3\./);
  assert.deepEqual(seen.anthropic[0].tools.slice(-2).map((t) => t.name), ["propose_price", "propose_trade"]);   // G2
  assert.deepEqual(seen.anthropic[0].tools, seen.anthropic[1].tools);
});

test("propose_price: another manager's moves, none left, one running, or a second one: an error result, no card", async () => {
  const token = await signUp();
  await withSnapshot();
  const ask = async (input, n = 1) => {
    const blocks = [start(10)];
    for (let i = 0; i < n; i++) blocks.push(...toolUse(i, `p${i}`, "propose_price", input));
    const seen = fakeNet({ rounds: [[...blocks, ...end("tool_use")], [start(1), ...textBlock(0, "ok"), ...end("end_turn")]] });
    const ev = await events(await call("/chat", { manager: "Marcus", token, message: "q" }));
    await Promise.all(waits);
    return { ev, results: seen.anthropic[1].messages.at(-1).content };
  };
  let r = await ask({ moves: "Tyler: +A -B", why: "x" });
  assert.ok(!r.ev.some((e) => e.event === "propose"));
  assert.ok(r.results[0].is_error); assert.match(r.results[0].content, /only Marcus's own/);
  r = await ask({ moves: "+A -B", why: "x" }, 2);                        // one an answer
  assert.equal(r.ev.filter((e) => e.event === "propose").length, 1);
  assert.match(r.results[1].content, /One proposal an answer/);
  env.DB.raw.prepare("INSERT INTO usage (manager, day, pricings) VALUES ('Marcus', ?, 3) ON CONFLICT(manager, day) DO UPDATE SET pricings = 3").run(leagueDay());
  r = await ask({ moves: "+A -B", why: "x" });
  assert.ok(!r.ev.some((e) => e.event === "propose"));
  assert.match(r.results[0].content, /used today's 3 pricings/);
  env.DB.raw.prepare("UPDATE usage SET pricings = 1").run();
  env.DB.raw.prepare("INSERT INTO price_jobs (id, manager, state, created, day, counted) VALUES ('RRRRRRRRRRRRRRRRRRRRRR', 'Marcus', 'running', ?, ?, 1)")
    .run(Math.floor(Date.now() / 1000), leagueDay());
  r = await ask({ moves: "+A -B", why: "x" });
  assert.match(r.results[0].content, /already running/);
  env.DB.raw.prepare("DELETE FROM price_jobs").run();
  env.GITHUB_DISPATCH_TOKEN = undefined;                                   // not set up: no card either
  r = await ask({ moves: "+A -B", why: "x" });
  assert.ok(!r.ev.some((e) => e.event === "propose")); assert.match(r.results[0].content, /isn't set up/);
});

// ------------------------------------------------------------------ /price

test("/price: his session, the moves' shape, the dispatch (job id only), the counter, one running", async () => {
  const token = await signUp();
  const seen = fakeNet();
  let [s, b] = await jsonOf(await call("/price", { manager: "Marcus", token: "x".repeat(40), moves: "+A -B" }));
  assert.equal(s, 401);
  [s, b] = await startPricing(token, "Tyler: +A -B");
  assert.equal(s, 400); assert.match(b.error, /only Marcus's own/);
  assert.equal(seen.github.length, 0);
  [s, b] = await startPricing(token);
  assert.equal(s, 200, JSON.stringify(b));
  assert.equal(b.job.state, "pending"); assert.equal(b.job.moves, "Marcus: +Jalen Okoro -Marcus Vance");
  assert.deepEqual(b.pricings, { used: 1, cap: 3, left: 2 });
  assert.equal(seen.github.length, 1);
  const g = seen.github[0];
  assert.deepEqual(g.init.body, { ref: "main", inputs: { job: b.job.id } });
  assert.ok(!JSON.stringify(g).includes("Okoro"), "the moves never go to GitHub");
  const row = job(b.job.id);
  assert.equal(row.manager, "Marcus"); assert.equal(row.chat_id, CHAT); assert.equal(row.counted, 1); assert.equal(row.day, leagueDay());
  // one running a manager: a second tap is refused, uncounted
  [s, b] = await startPricing(token);
  assert.equal(s, 409); assert.match(b.error, /already running/);
  assert.equal(usage().pricings, 1);
  assert.equal(seen.github.length, 1);
  // /history and /price_status carry the counter
  [s, b] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.deepEqual(b.pricings, { used: 1, cap: 3, left: 2 });
  assert.equal(b.jobs.length, 1); assert.equal(b.jobs[0].state, "pending");
  [s, b] = await jsonOf(await call("/history", { manager: "Marcus", token }));
  assert.deepEqual(b.pricings, { used: 1, cap: 3, left: 2 });
});

test("/price: the daily cap (3), and no setup means no pricing", async () => {
  const token = await signUp();
  fakeNet();
  env.DB.raw.prepare("INSERT INTO usage (manager, day, pricings) VALUES ('Marcus', ?, 3)").run(leagueDay());
  let [s, b] = await startPricing(token);
  assert.equal(s, 429); assert.match(b.error, /today's 3 pricings/);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM price_jobs").get().n, 0);
  env.GITHUB_DISPATCH_TOKEN = undefined;
  [s, b] = await startPricing(token);
  assert.equal(s, 503); assert.match(b.error, /isn't set up/);
});

test("/price: the job says which of the day's pricings it is; a refund gives his second back whole", async () => {
  const token = await signUp();
  env.DB.raw.prepare("INSERT INTO usage (manager, day, pricings) VALUES ('Marcus', ?, 1)").run(leagueDay());
  fakeNet();
  let [, b] = await startPricing(token);
  assert.equal(b.job.n, 2); assert.equal(b.job.day, leagueDay());
  [, b] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.equal(b.jobs[0].n, 2); assert.equal(b.jobs[0].day, leagueDay());
  env.DB.raw.prepare("UPDATE price_jobs SET created = created - 3600").run();         // it never came back
  [, b] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.equal(b.jobs[0].state, "failed"); assert.equal(b.jobs[0].n, undefined);
  assert.equal(usage().pricings, 1);
});

test("/price: a dispatch GitHub refuses or rate-limits is given back, and its body never echoed", async () => {
  const token = await signUp();
  fakeNet({ github: 500 });
  let [s, b] = await startPricing(token);
  assert.equal(s, 502); assert.match(b.error, /GitHub answered 500.*didn't use one/);
  assert.ok(!b.error.includes("secret detail"));
  assert.equal(usage().pricings, 0);
  const j = env.DB.raw.prepare("SELECT * FROM price_jobs").get();
  assert.equal(j.state, "failed"); assert.equal(j.counted, 0); assert.ok(j.delivered);   // never shown again
  fakeNet({ github: 403, ghHeaders: { "x-ratelimit-remaining": "0" } });
  [s, b] = await startPricing(token);
  assert.equal(s, 503); assert.match(b.error, /GitHub is busy/);
  assert.equal(usage().pricings, 0);
  globalThis.fetch = async () => { throw new Error("down"); };
  [s, b] = await startPricing(token);
  assert.equal(s, 502); assert.match(b.error, /didn't answer/);
  assert.equal(usage().pricings, 0);
  [s, b] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.deepEqual(b.jobs, []);
});

// ------------------------------------------------------------------ the runner's routes

test("/price_job and /price_result: the upload token, never a browser; unknown, finished and failed jobs refused", async () => {
  const token = await signUp();
  fakeNet();
  const [, b] = await startPricing(token);
  const id = b.job.id;
  assert.equal((await getJob(id, { origin: null })).status, 401);
  assert.equal((await getJob(id, { origin: null, headers: { Authorization: "Bearer nope" } })).status, 401);
  assert.equal((await getJob(id, { origin: "https://gm.test", headers: runner.headers })).status, 403);
  assert.equal((await getJob("ZZZZZZZZZZZZZZZZZZZZZZ")).status, 404);
  assert.equal((await getJob("bad id")).status, 400);
  let [s, j] = await jsonOf(await getJob(id));
  assert.equal(s, 200); assert.deepEqual(j, { id, manager: "Marcus", moves: "Marcus: +Jalen Okoro -Marcus Vance", kind: "moves" });   // G2: kind
  assert.equal(job(id).state, "running"); assert.ok(job(id).fetched);
  assert.equal((await getJob(id)).status, 200);                    // a retried step may fetch again
  assert.equal((await postResult({ job: id, verdict: "answered", summary: "x" }, { origin: null })).status, 401);
  assert.equal((await postResult({ job: "ZZZZZZZZZZZZZZZZZZZZZZ", verdict: "answered", summary: "x" })).status, 404);
  assert.equal((await postResult({ job: id, verdict: "maybe", summary: "x" })).status, 400);
  [s, j] = await jsonOf(await postResult({ job: id, verdict: "answered", summary: "**Price:** ...", result: { steps: [] },
    run: "the 6:03 AM nightly run" }));
  assert.equal(s, 200); assert.equal(j.stored, "done");
  assert.equal(job(id).state, "done"); assert.equal(usage().pricings, 1);           // a result counts
  assert.equal((await postResult({ job: id, verdict: "answered", summary: "again" })).status, 409);   // finished
  assert.equal((await getJob(id)).status, 409);
  const st = (await jsonOf(await call("/price_status", { manager: "Marcus", token })))[1];
  assert.equal(st.jobs[0].state, "done"); assert.equal(st.jobs[0].result.summary, "**Price:** ...");
  assert.equal(st.jobs[0].result.run, "the 6:03 AM nightly run"); assert.ok(st.jobs[0].result.priced_at);
  // another manager never sees it
  const t2 = await signUp("Tyler", "TYLR-CODE-0001");
  assert.deepEqual((await jsonOf(await call("/price_status", { manager: "Tyler", token: t2 })))[1].jobs, []);
});

test("a refusal and an engine error give the pricing back; the error's text isn't kept", async () => {
  const token = await signUp();
  fakeNet();
  let [, b] = await startPricing(token);
  let [s] = await jsonOf(await postResult({ job: b.job.id, verdict: "refused", summary: "Okoro is on Tyler's roster." }));
  assert.equal(s, 200);
  assert.equal(job(b.job.id).state, "refused"); assert.equal(usage().pricings, 0);
  assert.equal(JSON.parse(job(b.job.id).result).summary, "Okoro is on Tyler's roster.");
  await jsonOf(await call("/price_ack", { manager: "Marcus", token, job: b.job.id }));
  [, b] = await startPricing(token);
  assert.equal(usage().pricings, 1);
  [s] = await jsonOf(await postResult({ job: b.job.id, verdict: "error", summary: "the engine failed (KeyError: Okoro)" }));
  assert.equal(s, 200);
  assert.equal(job(b.job.id).state, "failed"); assert.equal(job(b.job.id).result, null); assert.equal(usage().pricings, 0);
  // a repeated result can't refund twice
  assert.equal((await postResult({ job: b.job.id, verdict: "refused", summary: "x" })).status, 409);
  assert.equal(usage().pricings, 0);
});

test("no result in 5 minutes: failed and given back; a late result is dropped", async () => {
  const token = await signUp();
  fakeNet();
  const [, b] = await startPricing(token);
  env.DB.raw.prepare("UPDATE price_jobs SET created = created - ?").run(PRICE_TIMEOUT_S + 1);
  const [, st] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.equal(st.jobs[0].state, "failed"); assert.deepEqual(st.pricings, { used: 0, cap: 3, left: 3 });
  const [s, r] = await jsonOf(await postResult({ job: b.job.id, verdict: "answered", summary: "late" }));
  assert.equal(s, 409); assert.match(r.error, /failed: dropped/);
  assert.equal(job(b.job.id).result, null);
  // and the runner's own late fetch
  const [, b2] = await startPricing(token);
  env.DB.raw.prepare("UPDATE price_jobs SET created = created - ? WHERE id = ?").run(PRICE_TIMEOUT_S + 1, b2.job.id);
  assert.equal((await getJob(b2.job.id)).status, 409);
  assert.equal(job(b2.job.id).state, "failed"); assert.equal(usage().pricings, 0);
});

test("the plain text: deleted when the page acks, and after 24 hours undelivered", async () => {
  const token = await signUp();
  fakeNet();
  let [, b] = await startPricing(token);
  assert.deepEqual((await jsonOf(await call("/price_ack", { manager: "Marcus", token, job: b.job.id })))[1], { acked: false });  // running
  await postResult({ job: b.job.id, verdict: "answered", summary: "S", result: { a: 1 } });
  const t2 = await signUp("Tyler", "TYLR-CODE-0001");
  assert.deepEqual((await jsonOf(await call("/price_ack", { manager: "Tyler", token: t2, job: b.job.id })))[1], { acked: false });
  assert.deepEqual((await jsonOf(await call("/price_ack", { manager: "Marcus", token, job: b.job.id })))[1], { acked: true });
  let row = job(b.job.id);
  assert.equal(row.moves, null); assert.equal(row.result, null); assert.equal(row.pid, null); assert.equal(row.chat_id, null);
  assert.equal(row.manager, "Marcus"); assert.equal(row.state, "done"); assert.ok(row.created && row.finished && row.delivered);
  assert.equal(usage().pricings, 1);                                     // the counter keeps it
  [, b] = await startPricing(token);
  await postResult({ job: b.job.id, verdict: "answered", summary: "S2", result: {} });
  env.DB.raw.prepare("UPDATE price_jobs SET finished = finished - ?, created = created - ? WHERE id = ?").run(RESULT_TTL_S + 1, RESULT_TTL_S + 1, b.job.id);
  const [, st] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.deepEqual(st.jobs, []);
  row = job(b.job.id);
  assert.equal(row.moves, null); assert.equal(row.result, null); assert.ok(row.delivered);
});

// ------------------------------------------------------------------ the GM's read

test("the GM's read: built from the stored result, once a job, not one of the day's 40, no proposal in it", async () => {
  const token = await signUp();
  await withSnapshot();
  let seen = fakeNet();
  const [, b] = await startPricing(token);
  await postResult({ job: b.job.id, verdict: "answered", summary: "Wk 8: vs Tyler 54.1% → 58.9% (+4.8%)", result: {}, run: "the 6:03 AM nightly run" });
  seen = fakeNet({ rounds: [[start(10), ...toolUse(0, "q", "propose_price", { moves: "+A -B", why: "x" }), ...end("tool_use")],
    [start(10), ...textBlock(0, "A real gain."), ...end("end_turn")]] });
  const ev = await events(await call("/chat", { manager: "Marcus", token, turns: [], price_read: b.job.id, message: "ignored" }));
  await Promise.all(waits);
  assert.equal(ev.at(-1).event, "done");
  const sent = seen.anthropic[0].messages.at(-1);
  assert.equal(sent.role, "user");
  assert.match(sent.content, /Automatic message/); assert.match(sent.content, /58\.9%/);
  assert.match(sent.content, /Request: Marcus: \+Jalen Okoro -Marcus Vance/);
  assert.ok(!sent.content.includes("ignored"), "the page's text never stands in for the result");
  assert.ok(!ev.some((e) => e.event === "propose"));
  assert.match(seen.anthropic[1].messages.at(-1).content[0].content, /Don't propose another/);
  const u = usage();
  assert.equal(u.messages, 0); assert.ok(u.cost_usd > 0);
  // once a job
  const [s, e2] = await jsonOf(await call("/chat", { manager: "Marcus", token, price_read: b.job.id }));
  assert.equal(s, 409); assert.match(e2.error, /already read/);
  // not someone else's, not a running one
  const t2 = await signUp("Tyler", "TYLR-CODE-0001");
  assert.equal((await call("/chat", { manager: "Tyler", token: t2, price_read: b.job.id })).status, 404);
});

test("readMessage: a refusal asks for an explanation, not a new pricing", () => {
  const t = readMessage("Marcus: +A -B", { verdict: "refused", summary: "A is on Tyler's roster." });
  assert.match(t, /refused/); assert.match(t, /on Tyler's roster/); assert.match(t, /Don't propose another pricing/);
});

// ------------------------------------------------------------------ the migration

test("0004: the pricing table and column on a pre-GP1 database; a second run stops at the ALTER", () => {
  const pre = SCHEMA.replace(/\n\s*pricings\s+INTEGER[^\n]*\n/, "\n")
    .replace(/-- GP1 \(12-03\): the GM's engine pricings[\s\S]*?CREATE INDEX IF NOT EXISTS price_jobs_by_manager[^\n]*\n/, "");
  assert.ok(!/pricings|price_jobs/.test(pre.replace(/--[^\n]*/g, "")));
  const db = new DatabaseSync(":memory:");
  db.exec(pre);
  db.prepare("INSERT INTO usage (manager, day, messages) VALUES ('Marcus', '2026-12-02', 4)").run();
  db.exec(M0004);
  assert.equal(db.prepare("SELECT pricings FROM usage").get().pricings, 0);
  db.prepare("INSERT INTO price_jobs (id, manager, state, created, day) VALUES ('a', 'Marcus', 'pending', 1, 'd')").run();
  assert.throws(() => db.prepare("INSERT INTO price_jobs (id, manager, state, created, day) VALUES ('b', 'Marcus', 'running', 1, 'd')").run(), /UNIQUE/);
  db.prepare("INSERT INTO price_jobs (id, manager, state, created, day) VALUES ('c', 'Marcus', 'done', 1, 'd')").run();
  assert.throws(() => db.exec(M0004), /duplicate column/);
  // the new database's schema and the migration agree on the table
  const cols = (d) => d.prepare("PRAGMA table_info(price_jobs)").all().map((c) => `${c.name}:${c.type}:${c.notnull}`);
  const fresh = new DatabaseSync(":memory:");
  fresh.exec(SCHEMA);
  assert.deepEqual(cols(db), cols(fresh));
});

// ------------------------------------------------------------------ the page's pure parts

const PUB = { manager: "Marcus", horizon: { kind: "monday", first_week: 8, budget_week: 8 },
  steps: [{ step: 1, kind: "monday", move: { kind: "add_drop", add: "Jalen Okoro", drop: "Marcus Vance" },
    budget_week: 8, adds_left_before: 3, adds_left_after: 2, drop_keep: 0.04, also_wanted_by: [["Tyler", ["Balanced"]]] }],
  total: { weeks: [{ week: 8, opponent: "Tyler", wp_before: 0.541, wp_after: 0.589, dwp: 0.048, dpts: 31.5 },
    { week: 9, opponent: "Dana", wp_before: 0.472, wp_after: 0.48, dwp: 0.008, dpts: 0.02 },
    { week: 10, opponent: null, wp_before: null, wp_after: null, dwp: null, dpts: 0 }],
    odds: { title: 0.011, playoff: -0.002 }, noise: { within: false } } };

test("the result card: rows from gm_price.public's JSON, formatted only", () => {
  const c = resultCard({ verdict: "answered", summary: "S", result: PUB, run: "the 6:03 AM nightly run",
    priced_at: "2026-12-03T15:42:00.000Z" }, "Marcus: +Jalen Okoro -Marcus Vance", "P", "J");
  assert.equal(c.kind, "result"); assert.equal(c.pid, "P"); assert.equal(c.job, "J");
  assert.equal(c.sub, "Monday window · week 8 · priced 7:42 AM on the 6:03 AM nightly run");
  assert.deepEqual(c.rows, [
    ["Week 8 win chance vs Tyler", "54.1% → 58.9%", "+4.8%", "up"],
    ["Week 8 points", "", "+31.5", "up"],
    ["Week 9 win chance vs Dana", "47.2% → 48.0%", "+0.8%", "up"],
    ["Week 10", "no matchup", ""],
    ["Title odds", "", "+1.1%", "up"],
    ["Playoff Champion odds", "", "−0.2%", "dn"],
    ["Marcus Vance's keep chance", "", "4.0%", ""],     // DEC1
    ["Week 8 adds left", "", "3 → 2", ""]]);
  assert.deepEqual(c.flags, ["Also in Tyler's Advice: he may take Okoro first"]);
  const n = resultCard({ result: { ...PUB, total: { ...PUB.total, noise: { within: true } }, steps: [{ ...PUB.steps[0], kind: "claim", joins_week: 9, also_wanted_by: [] }] } }, "m");
  assert.deepEqual(n.flags, ["Within the noise: not a real gain"]);
  assert.match(n.sub, /^Chat claim · joins week 9/);
});

test("cards: round trip, the model can't forge one, and the GM sees plain text", () => {
  const c = { kind: "propose", pid: "P", moves: "Marcus: +A -B", when: "Mon 12-14 window · week 8 add" };
  assert.deepEqual(parseCard(cardTurn(c)), c);
  assert.ok(cardTurn(c).startsWith(CARD) && CARD.charCodeAt(0) === 1);
  assert.equal(parseCard("Just text"), null);
  assert.equal(parseCard(CARD + "{bad"), null);
  assert.equal(parseCard(CARD + JSON.stringify({ kind: "evil" })), null);
  // the page strips \u0001 from everything the model streams, so its text can never start a card
  assert.equal(parseCard(clean(cardTurn(c))), null);
  assert.equal(cardText(c), "[Proposed a pricing: Marcus: +A -B]");
  assert.match(cardText({ kind: "result", moves: "Marcus: +A -B", sub: "priced 7:42 AM", summary: "Wk 8 +4.8%" }),
    /^\[Engine price of Marcus: \+A -B, priced 7:42 AM\]\nWk 8 \+4\.8%$/);
  assert.match(cardText({ kind: "failed", moves: "m" }), /didn't come back/);
  assert.equal(counterText(2, 3), "Pricings left today: 2 of 3");
  assert.equal(refusalReason("Okoro is on Tyler's roster.\n\nAccepted forms:\n- `Nick: +<add>`"), "Okoro is on Tyler's roster.");
});

test("moveParts: adds green, drops red, IL and the words plain", () => {
  assert.deepEqual(moveParts("Marcus: +Jalen Okoro -Marcus Vance").map((x) => [x.k, x.t]),
    [["add", "+ Jalen Okoro"], ["drop", "− Marcus Vance"]]);
  assert.deepEqual(moveParts("Marcus: +Nickeil Alexander-Walker IL+Theo Banks; +Sam Free to IL claim; hold Ausar Thompson").map((x) => x.k),
    ["add", "il", "sep", "add", "word", "word", "sep", "word"]);
});

// ------------------------------------------------------------------ the page's wiring (source)

const pub = (f) => readFileSync(new URL(`../public/${f}`, import.meta.url), "utf8");

test("the page: the counter under the chat box, polling only while one runs (and on opening and coming back)", () => {
  const html = pub("index.html");
  assert.match(html, /<form class="comp" id="comp">[\s\S]*id="pleft" hidden><span id="pleftT"><\/span><i class="pdots" id="pdots"[\s\S]*<\/form>/);
  const js = pub("app.js");
  // the only timers that poll: after a tap, while one runs, and a back-off after a failed poll
  const timers = [...js.matchAll(/pollT = setTimeout\(poll, ([^)]+)\)/g)].map((m) => m[1]);
  assert.deepEqual(timers.sort(), ["POLL_MS", "POLL_MS", "POLL_MS * 3"]);
  assert.match(js, /if \(jobs\.some\(live\)\) pollT = setTimeout\(poll, POLL_MS\);/);
  assert.match(js, /function onVisible\(\) \{[\s\S]*?poll\(\);[\s\S]*?\}/);
  assert.match(js, /if \(!noPoll\) poll\(\);/);
  // the cards are stored like every turn: sealed (sealTurns), as assistant turns, then acked
  assert.match(js, /turns: await sealTurns\(who, add\)/);
  assert.match(js, /await api\("\/price_ack"/);
  assert.ok(js.indexOf('await api("/store", body);\n    if (!target.stored)') < js.indexOf('await api("/price_ack"'));
  // the read isn't one of the day's messages
  assert.match(js, /price_read: j\.id \}, bubble, \{ count: false \}\)/);
  // still: model text only through render(), and the model's text can't carry a card
  const inner = [...js.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)].map((m) => m[1].trim());
  assert.deepEqual([...new Set(inner)], ["render(text)", "render(answer)"]);
  assert.match(js, /answer \+= clean\(d\.t\);/);
  // the hub text rule: the page's new words are short
  for (const s of ["Price this move?", "Not now", "Price it", "About a minute. You can keep chatting; the numbers land here."]) {
    assert.ok(js.includes(s), s);
  }
});

test("the prompt: the GM proposes and never prices on its own; it never guesses while one runs", async () => {
  const { GENERAL, managerBlock } = await import("../src/prompt.js");
  assert.ok(!/You can't price a new move yet/.test(GENERAL));
  assert.match(GENERAL, /propose_price/); assert.match(GENERAL, /Not for a trade: that's propose_trade/);   // G2
  assert.ok(!/Never for trades/.test(GENERAL));
  assert.match(GENERAL, /You never start a pricing/); assert.match(GENERAL, /no estimate, no guess/);
  assert.match(GENERAL, /At most one proposal an answer/);
  assert.match(managerBlock("Marcus", "2026-12-03", "Nick", 2), /Pricings he has left today: 2\.$/);
  assert.ok(!/Pricings/.test(managerBlock("Marcus", "2026-12-03")));
});

test("GENERAL (12-03): players outside the snapshot can be priced; a later window is priced as the claim", async () => {
  const { GENERAL } = await import("../src/prompt.js");
  assert.match(GENERAL, /Yahoo's full projection list, which has more players than your snapshot/);
  assert.match(GENERAL, /never tell him the engine can't price someone/);
  assert.match(GENERAL, /if the engine can't price him, it says why and the pricing is given back/);
  assert.match(GENERAL, /the engine prices it as a claim joining that Monday/);
  assert.match(GENERAL, /the only difference is which week's add it uses/);
  // LC1: the later claim is priced now ("claim week N"), up to two weeks past the week moves now count from
  assert.ok(!/can't be priced yet/.test(GENERAL));
  assert.match(GENERAL, /A claim that joins a later Monday \(a claim posted after a later window closes\) is priced with "claim week N"/);
  assert.match(GENERAL, /say which Monday it joins and which week's add it uses/);
  assert.match(GENERAL, /league\.move\.weeks\[0\] \+ 1 or \+ 2\); past that, say it can be priced later and when/);
  assert.match(GENERAL, /Never price the move he can make now in its place without saying so/);
});

// ------------------------------------------------------------------ LC1: a claim joining a later Monday

test("LC1 normMoves: claim week N is the grammar", () => {
  assert.equal(normMoves(MGRS, "Marcus", "+Tristan da Silva -Pascal Siakam claim week 9; weeks 9-11"),
    "Marcus: +Tristan da Silva -Pascal Siakam claim week 9; weeks 9-11");
  assert.equal(normMoves(MGRS, "Marcus", "Marcus: +A -B; +C -D claim wk 10"), "Marcus: +A -B; +C -D claim wk 10");
});

test("LC1 whenLabel: claim week N joins week N's Monday and uses a week N-1 add", () => {
  const chat = { league: { move: { kind: "chat", effective: "2026-12-14", budget_week: 7, weeks: [8, 9] },
    weeks: { ...SNAP.league.weeks, "10": ["2026-12-28", "2027-01-03"] } } };
  assert.equal(whenLabel(chat, "Marcus: +A -B claim week 9"), "Chat claim · joins Mon 12-21 · week 8 add");
  assert.equal(whenLabel(chat, "Marcus: +A -B; +C -D CLAIM WK 10; weeks 8-10"), "Chat claim · joins Mon 12-28 · week 9 add");
  // a week the snapshot doesn't list: the week, no date
  assert.equal(whenLabel(chat, "Marcus: +A -B claim week 11"), "Chat claim · joins week 11 · week 10 add");
  // on the Monday horizon too, and a plain claim is unchanged
  assert.equal(whenLabel(SNAP, "Marcus: +A -B claim week 9"), "Chat claim · joins Mon 12-21 · week 8 add");
  assert.equal(whenLabel(chat, "Marcus: +A -B claim"), "Chat claim · joins Mon 12-14 · week 7 add");
});

test("LC1 the tokenizer keeps claim week N together, and the cards' separator has no space before it", () => {
  assert.deepEqual(moveParts("Marcus: +Tristan da Silva -Pascal Siakam claim week 9; weeks 9-11").map((x) => [x.k, x.t]),
    [["add", "+ Tristan da Silva"], ["drop", "− Pascal Siakam"], ["word", "claim week 9"], ["sep", ";"], ["word", "weeks 9-11"]]);
  assert.deepEqual(moveParts("Marcus: +Sam Free to IL claim wk 10").map((x) => [x.k, x.t]),
    [["add", "+ Sam Free"], ["word", "to IL"], ["word", "claim wk 10"]]);
  // 12-03 live: "claim ; weeks 8-10"
  assert.equal(partsLine("Marcus: +Tristan da Silva -Pascal Siakam claim; weeks 8-10"),
    "+ Tristan da Silva − Pascal Siakam claim; weeks 8-10");
  assert.equal(partsLine("Marcus: +A -B; +C -D claim week 9"), "+ A − B; + C − D claim week 9");
  const js = readFileSync(new URL("../public/app.js", import.meta.url), "utf8");
  assert.match(js, /for \(const x of partsLayout\(moves\)\)/);
  assert.ok(!/createTextNode\("; "\)/.test(js));
});

test("LC1 the result card says when as the confirm card does, with the date", () => {
  const snapChat = { league: { move: { kind: "chat", effective: "2026-12-14", budget_week: 7, weeks: [8, 9] }, weeks: SNAP.league.weeks } };
  const step = (o) => ({ ...PUB.steps[0], also_wanted_by: [], ...o });
  // 12-03 live: the plain chat claim (confirm "joins Mon 12-14", the result said "joins week 8")
  const plain = { ...PUB, horizon: { kind: "chat", first_week: 8, budget_week: 7 },
    steps: [step({ kind: "chat", budget_week: 7, joins_week: 8, joins: "2026-12-14" })] };
  assert.equal(whenOfResult(plain), whenLabel(snapChat, "Marcus: +A -B claim"));
  assert.match(resultCard({ result: plain, run: "the 8:20 AM refresh run", priced_at: "2026-12-03T16:45:00.000Z" }, "m").sub,
    /^Chat claim · joins Mon 12-14 · week 7 add · priced 8:45 AM on the 8:20 AM refresh run$/);
  // a later claim, alone and after a move made now: the claim's Monday and add
  const later = { ...plain, horizon: { ...plain.horizon, claim_week: 9, claim_joins: "2026-12-21" },
    steps: [step({ kind: "claim", budget_week: 8, joins_week: 9, joins: "2026-12-21" })] };
  assert.equal(whenOfResult(later), whenLabel(snapChat, "Marcus: +A -B claim week 9"));
  const mixed = { ...later, steps: [plain.steps[0], later.steps[0]] };
  assert.equal(whenOfResult(mixed), "Chat claim · joins Mon 12-21 · week 8 add");
  // a Monday move with its date reads like the confirm card's window line
  const mon = { ...PUB, steps: [step({ joins_week: 8, joins: "2026-12-14" })] };
  assert.equal(whenOfResult(mon), whenLabel(SNAP, "Marcus: +A -B"));
  // an engine result from before LC1 (no "joins"): as before
  assert.equal(whenOfResult(PUB), "Monday window · week 8");
});

test("LC1 propose_price's description teaches claim week N", () => {
  const d = PROPOSE_DEF.input_schema.properties.moves.description;
  assert.match(d, /"claim week N" at a step's end for a chat claim joining week N's Monday, posted during week N-1/);
  assert.match(d, /league\.move\.weeks\[0\] \+ 1 or \+ 2, one claim week a request/);
});

// ------------------------------------------------------------------ S8: a hold at a later claim's window

test("S8 normMoves and whenLabel: hold X week N with a claim joining week N", () => {
  const t = "Marcus: hold Paolo Banchero week 9; +Tristan da Silva -Pascal Siakam claim week 9";
  assert.equal(normMoves(MGRS, "Marcus", t), t);
  const chat = { league: { move: { kind: "chat", effective: "2026-12-14", budget_week: 7, weeks: [8, 9] }, weeks: SNAP.league.weeks } };
  // the claim's Monday and add, not the hold's "week 9" read as a claim week
  assert.equal(whenLabel(chat, t), "Chat claim · joins Mon 12-21 · week 8 add");
  assert.equal(whenLabel(SNAP, "Marcus: hold Theo Banks week 9; +A -B claim"), "Chat claim · joins Mon 12-21 · week 8 add");
});

test("S8 the tokenizer keeps week N with the hold, hyphenated names included", () => {
  assert.deepEqual(moveParts("Marcus: hold Paolo Banchero week 9; +Tristan da Silva -Pascal Siakam claim week 9").map((x) => [x.k, x.t]),
    [["word", "hold Paolo Banchero week 9"], ["sep", ";"], ["add", "+ Tristan da Silva"], ["drop", "− Pascal Siakam"],
      ["word", "claim week 9"]]);
  assert.deepEqual(moveParts("Marcus: hold Nickeil Alexander-Walker, Karl-Anthony Towns wk 10; +A -B claim wk 10").map((x) => x.t),
    ["hold Nickeil Alexander-Walker, Karl-Anthony Towns wk 10", ";", "+ A", "− B", "claim wk 10"]);
  assert.equal(partsLine("Marcus: hold Paolo Banchero week 9; +A -B claim week 9"), "hold Paolo Banchero week 9; + A − B claim week 9");
});

test("S8 the result card shows the hold step with its window", () => {
  const step = (o) => ({ ...PUB.steps[0], also_wanted_by: [], ...o });
  const res = { ...PUB, horizon: { kind: "chat", first_week: 8, budget_week: 7, claim_week: 9, claim_joins: "2026-12-21" },
    steps: [{ step: 1, kind: "hold", hold: ["Paolo Banchero"], hold_week: 9, joins: "2026-12-21", weeks: [{ week: 9, dwp: -0.01 }],
      notes: [] }, step({ step: 2, kind: "claim", budget_week: 8, joins_week: 9, joins: "2026-12-21" })] };
  const card = resultCard({ result: res, run: "r", priced_at: "2026-12-03T16:45:00.000Z" }, "m");
  assert.deepEqual(card.rows.find((r) => /held in IL/.test(r[0])), ["Paolo Banchero held in IL", "Mon 12-21", "", ""]);
  assert.match(card.sub, /^Chat claim · joins Mon 12-21 · week 8 add/);
  // a hold that changes nothing (no weeks) shows no row; a hold at this window says so
  const none = { ...res, steps: [{ ...res.steps[0], weeks: null }, res.steps[1]] };
  assert.ok(!resultCard({ result: none }, "m").rows.some((r) => /held in IL/.test(r[0])));
  const now = { ...res, steps: [{ ...res.steps[0], hold_week: undefined, joins: undefined }] };
  assert.deepEqual(resultCard({ result: now }, "m").rows.find((r) => /held in IL/.test(r[0])),
    ["Paolo Banchero held in IL", "this window", "", ""]);
  // the hold uses no add
  assert.equal(card.rows.filter((r) => /adds left/.test(r[0])).length, 1);
});

test("S8 propose_price and the GM's instructions teach hold X week N", async () => {
  const d = PROPOSE_DEF.input_schema.properties.moves.description;
  assert.match(d, /"hold X week N" first with a claim joining week N/);
  const { GENERAL } = await import("../src/prompt.js");
  assert.match(GENERAL, /put "hold X week N" first \(N the claim's week\); the engine refuses it when he is back by then/);
});

// FX7 (E16): with a grid, the row is the grid's own count, as drawn under it; without one it is the simulation's
// average, and says so (one card had −0.3, +1.7 and −1.2 over a grid saying 0, +3 and −1)
test("Nick 12-09: each week's net starts under its points, a signed number (shown even at 0.0)", () => {
  const W = { ...PUB, total: { ...PUB.total, weeks: [
    { week: 8, opponent: "Tyler", wp_before: 0.84, wp_after: 0.803, dwp: -0.037, dpts: -24.3, dstarts: -0.62 },
    { week: 9, opponent: "Dana", wp_before: 0.266, wp_after: 0.292, dwp: 0.026, dpts: 17.6, dstarts: 0.71 },
    { week: 10, opponent: "Jordan", wp_before: 0.68, wp_after: 0.665, dwp: -0.015, dpts: -12.3, dstarts: 0.01 }] } };
  const rows = resultCard({ result: W }, "m").rows;
  assert.deepEqual(rows.slice(0, 9), [
    ["Week 8 win chance vs Tyler", "84.0% → 80.3%", "−3.7%", "dn"],
    ["Week 8 points", "", "−24.3", "dn"],
    ["Week 8 average starts", "", "−0.6", "dn"],
    ["Week 9 win chance vs Dana", "26.6% → 29.2%", "+2.6%", "up"],
    ["Week 9 points", "", "+17.6", "up"],
    ["Week 9 average starts", "", "+0.7", "up"],
    ["Week 10 win chance vs Jordan", "68.0% → 66.5%", "−1.5%", "dn"],
    ["Week 10 points", "", "−12.3", "dn"],
    ["Week 10 average starts", "", "0.0", ""]]);
  const g = { ...W, grid: { weeks: [{ week: 8, starts: [36, 36] }, { week: 9, starts: [35, 38] }, { week: 10, starts: [40, 39] }] } };
  assert.deepEqual(resultCard({ result: g }, "m").rows.filter((r) => /starts$/.test(r[0])),
    [["Week 8 starts", "", "0", ""], ["Week 9 starts", "", "+3", "up"], ["Week 10 starts", "", "−1", "dn"]]);
  // an older result with no starts: no row (pinned by the card test above)
});
