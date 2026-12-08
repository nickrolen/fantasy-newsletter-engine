// G2 (claude/HANDOFF_G2_TRADE_PRICING_2026-12-08.md): the GM prices trades. propose_trade's shape checks; the tool
// for every manager whatever MOVES_LIVE says; the confirm card; /price with kind "trade" (the dispatch carries the
// job id only; the same counter and give-back); the runner sees the job's kind; a trade's 7-minute timeout; the GM's
// read of a trade; the page's pure parts (tradeSides, tradeResultCard, cardText); end to end with a fake runner.
// The harness is gp1.test.js's. Made-up league (Marcus, Tyler, Dana, Jordan).
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, leagueDay } from "../src/index.js";
import { normTrade, isTrade, timeoutFor, readMessage, TradeShapeRefused, PRICE_TIMEOUT_S, TRADE_TIMEOUT_S, PROPOSE_TRADE_DEF,
  normMoves, MovesRefused } from "../src/pricing.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { cardTurn, parseCard, cardText, tradeSides, tradeResultCard, isTradeText } from "../public/pricing.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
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


const TRADE = "Marcus trade Dana: gives Leo Vance, 2027 1st; gets 2027 1st (Dana)";
// gm_trade.public's card, as the engine writes it (made-up numbers)
const CARD_JSON = { head: "Trade priced", from: "from Mon 12-14",
  sides: ["Marcus gets Dana's 2027 1st", "Dana gets Marcus's 2027 1st + Leo Vance"], drops: [], cols: ["Marcus", "Dana"],
  rows: [
    { k: "title", label: "Title odds", cells: [{ v: "31.0% → 29.8%", d: "−1.2%", dir: "down", noise: "" },
      { v: "18.4% → 20.1%", d: "+1.7%", dir: "up", noise: "" }] },
    { k: "money", label: "Expected money, both pots", cells: [{ v: "+$12 → +$7", d: "−$5", dir: "down", noise: "" },
      { v: "−$31 → −$28", d: "+$3", dir: "up", noise: "" }] },
    { k: "wk8", label: "Win % wk 8", cells: [{ v: "55% → 51%", d: "−4.2%", dir: "down", noise: "", sub: "vs Tyler" },
      { v: "47% → 49%", d: "+1.9%", dir: "up", noise: "within", sub: "vs Jordan" }] },
    { k: "keep", label: "Keep chance: Leo Vance", cells: [{ v: "41%", d: "", dir: "", noise: "" }, { v: "", d: "", dir: "", noise: "" }] }],
  picks: [{ h: "Dana's 2027 1st → Marcus", sub: "where it lands, after the trade",
    bars: [{ k: "Pick 1", p: "22%", w: "57.9%", h: "1.01: Ann Ray 44.1 (24-25); Bo Fry 40.2 (25-26) · 2 drafts: rough" },
      { k: "Pick 2", p: "38%", w: "100.0%", h: "1.02: …" }, { k: "Pick 3", p: "26%", w: "68.4%", h: "1.03: …" },
      { k: "Pick 4", p: "14%", w: "36.8%", h: "1.04: …" }] }],
  foot: ["Priced on the 12:07 AM nightly run on Tue 12-08 · 20,000 sims", "Picks aren't in the odds above."] };

// ------------------------------------------------------------------ the pure parts

test("normTrade: his name on one side, the grammar's shape, one line", () => {
  assert.equal(normTrade(MGRS, "Marcus", TRADE), TRADE);
  assert.equal(normTrade(MGRS, "Marcus", "price: dana TRADES marcus:  gets Leo Vance ;gives 2027 1st (Dana)"),
    "Dana trade Marcus: gets Leo Vance; gives 2027 1st (Dana)");          // his side second: the engine flips it
  for (const [text, why] of [["Tyler trade Dana: gives A; gets B", /only trades involving Marcus's own team/],
    ["Marcus trade Marcus: gives A; gets B", /two different managers/], ["Marcus trade Bob: gives A; gets B", /two of the league's managers/],
    ["Marcus: +A -B", /start with the two managers/], ["Marcus trade Dana: gives A", /both sides/],
    ["Marcus trade Dana: gives A; gets <b>", /grammar/], ["Marcus trade Dana: gives A\ngets B", /one line/],
    ["", /no trade/], [null, /no trade/], ["Marcus trade Dana: gives " + "A, ".repeat(200) + "; gets B", /limited/]]) {
    assert.throws(() => normTrade(MGRS, "Marcus", text), (e) => e instanceof TradeShapeRefused && why.test(e.message), String(text));
  }
  // and a trade is never a move: propose_price points to propose_trade
  assert.throws(() => normMoves(MGRS, "Marcus", "Marcus trade Dana: gives A; gets B"), MovesRefused);
});

test("isTrade and the timeouts: 7 minutes for a trade, 5 for moves", () => {
  assert.ok(isTrade(TRADE)); assert.ok(!isTrade("Marcus: +A -B")); assert.ok(!isTrade(null));
  assert.equal(timeoutFor(TRADE), TRADE_TIMEOUT_S); assert.equal(TRADE_TIMEOUT_S, 420);
  assert.equal(timeoutFor("Marcus: +A -B"), PRICE_TIMEOUT_S);
});

test("the propose_trade tool's text is constant and names no number", () => {
  assert.equal(PROPOSE_TRADE_DEF.name, "propose_trade");
  assert.deepEqual(PROPOSE_TRADE_DEF.input_schema.required, ["trade", "why"]);
  assert.ok(!/\d of \d/.test(JSON.stringify(PROPOSE_TRADE_DEF)));
  assert.match(PROPOSE_TRADE_DEF.description, /BOTH teams/);
});

test("the page's parts: the sides, the result card (the engine's strings), the GM's plain text", () => {
  assert.deepEqual(tradeSides(TRADE + "; Dana drops Max Pell"),
    ["Marcus gets 2027 1st (Dana)", "Dana gets Leo Vance, 2027 1st", "Dana drops Max Pell"]);
  assert.ok(isTradeText(TRADE));
  const c = tradeResultCard({ verdict: "answered", summary: "Trade priced, from Mon 12-14: ...", result: { card: CARD_JSON },
    priced_at: "2026-12-08T20:41:00Z" }, TRADE, "PID", "JOB");
  assert.equal(c.kind, "result"); assert.equal(c.head, "Trade priced"); assert.equal(c.sub, "from Mon 12-14 · priced 12:41 PM");
  assert.deepEqual(c.trade.cols, ["Marcus", "Dana"]);
  assert.deepEqual(c.trade.rows.map((r) => r.label), ["Title odds", "Expected money, both pots", "Win % wk 8", "Keep chance: Leo Vance"]);
  assert.equal(c.trade.rows[2].cells[1].noise, "within"); assert.equal(c.trade.rows[2].cells[0].sub, "vs Tyler");
  assert.equal(c.trade.picks[0].bars[0].p, "22%"); assert.match(c.trade.picks[0].bars[0].h, /2 drafts: rough$/);
  assert.deepEqual(c.trade.foot, CARD_JSON.foot);
  const back = parseCard(cardTurn(c));
  assert.deepEqual(back, JSON.parse(JSON.stringify(c)));
  assert.match(cardText(back), /^\[Engine price of the trade Marcus trade Dana: .*from Mon 12-14 · priced 12:41 PM\]\nTrade priced/);
  assert.equal(cardText({ kind: "propose", trade: true, moves: TRADE }), `[Proposed a trade pricing: ${TRADE}]`);
  // a malformed result still makes a card of strings only (nothing from it is HTML: the page uses textContent)
  const bad = tradeResultCard({ result: { card: { rows: [{ label: 5, cells: [{ v: { x: 1 } }] }], picks: "x" } } }, TRADE);
  assert.equal(bad.trade.rows[0].label, ""); assert.equal(bad.trade.rows[0].cells[0].v, ""); assert.deepEqual(bad.trade.picks, []);
  assert.equal(tradeResultCard({}, TRADE).head, "Trade priced");
});

test("readMessage: a trade's read names both teams and keeps the picks out of the numbers", () => {
  const t = readMessage(TRADE, { verdict: "answered", summary: "Title odds ...", run: "the 12:07 AM nightly run" });
  assert.match(t, /Trade: Marcus trade Dana/); assert.match(t, /for each team/);
  assert.match(t, /The picks are never in the odds or the money/);
  const r = readMessage(TRADE, { verdict: "refused", summary: "A pick is traded only for a pick" });
  assert.match(r, /The engine refused to price it/);
});

// ------------------------------------------------------------------ the tool in the loop

async function askTrade(token, input, extraEnv = {}) {
  Object.assign(env, extraEnv);
  const seen = fakeNet({ rounds: [
    [start(10), ...textBlock(0, "That needs both teams' numbers."), ...toolUse(1, "t1", "propose_trade", input), ...end("tool_use")],
    [start(10), ...textBlock(0, "Tap Price it if you want them."), ...end("end_turn")]] });
  const ev = await events(await call("/chat", { manager: "Marcus", token, message: "My 1st and Vance for Dana's 1st?" }));
  await Promise.all(waits);
  return { ev, seen };
}

for (const live of ["false", "true", "Marcus", "Tyler"]) {
  test(`propose_trade is in every manager's tools and draws the confirm card (MOVES_LIVE=${live})`, async () => {
    const token = await signUp();
    await withSnapshot();
    const { ev, seen } = await askTrade(token, { trade: TRADE, why: "his 1st and Vance for Dana's 1st" }, { MOVES_LIVE: live });
    const names = seen.anthropic[0].tools.map((t) => t.name);
    assert.ok(names.includes("propose_trade") && names.includes("propose_price"), names.join(","));
    assert.equal(names.indexOf("propose_trade"), names.indexOf("propose_price") + 1);
    const p = ev.find((e) => e.event === "propose");
    assert.ok(p, JSON.stringify(ev));
    assert.equal(p.data.moves, TRADE); assert.equal(p.data.trade, true); assert.equal(p.data.when, ""); assert.equal(p.data.left, 3);
    const back = seen.anthropic[1].messages.at(-1).content[0];
    assert.ok(!back.is_error); assert.match(back.content, /prices both teams/); assert.match(back.content, /give no number for it/);
    assert.equal(seen.github.length, 0, "a proposal never dispatches");
    assert.equal(usage().pricings ?? 0, 0); assert.equal(usage().lookups, 0);
  });
}

test("propose_trade refused: not his team, the shape, none left, one running (an error result, no card)", async () => {
  const token = await signUp();
  await withSnapshot();
  let { ev, seen } = await askTrade(token, { trade: "Tyler trade Dana: gives A; gets B", why: "x" });
  assert.ok(!ev.some((e) => e.event === "propose"));
  let back = seen.anthropic[1].messages.at(-1).content[0];
  assert.ok(back.is_error); assert.match(back.content, /Not proposed: only trades involving Marcus's own team/);
  ({ ev, seen } = await askTrade(token, { trade: TRADE }));
  assert.match(seen.anthropic[1].messages.at(-1).content[0].content, /say why/);
  env.DB.raw.prepare("INSERT INTO usage (manager, day, pricings) VALUES (?, ?, 3) ON CONFLICT(manager, day) DO UPDATE SET pricings = 3")
    .run("Marcus", leagueDay());
  ({ ev, seen } = await askTrade(token, { trade: TRADE, why: "x" }));
  assert.match(seen.anthropic[1].messages.at(-1).content[0].content, /used today's 3 pricings/);
});

// ------------------------------------------------------------------ /price kind trade, the runner, the counter

async function startTrade(token, moves = TRADE) {
  return jsonOf(await call("/price", { manager: "Marcus", token, chat_id: CHAT, moves, pid: "PPPPPPPPPPPPPPPPPPPPPP", kind: "trade" }));
}

test("/price kind trade: the shape, the dispatch (job id only), the counter, one running; the runner sees the kind", async () => {
  const token = await signUp();
  let seen = fakeNet();
  let [s, e] = await startTrade(token, "Tyler trade Dana: gives A; gets B");
  assert.equal(s, 400); assert.match(e.error, /only trades involving Marcus's own team/);
  [s, e] = await jsonOf(await call("/price", { manager: "Marcus", token, chat_id: CHAT, moves: TRADE, kind: "swap" }));
  assert.equal(s, 400); assert.match(e.error, /kind is moves or trade/);
  // a trade sent as moves is refused by the moves' shape (the page always says the kind)
  [s] = await jsonOf(await call("/price", { manager: "Marcus", token, chat_id: CHAT, moves: TRADE }));
  assert.equal(s, 400);
  let b;
  [s, b] = await startTrade(token);
  assert.equal(s, 200, JSON.stringify(b));
  assert.equal(b.job.kind, "trade"); assert.equal(b.job.moves, TRADE); assert.deepEqual(b.pricings, { used: 1, cap: 3, left: 2 });
  assert.equal(seen.github.length, 1);
  assert.deepEqual(seen.github[0].init.body, { ref: "main", inputs: { job: b.job.id } });     // the job id only
  assert.ok(!JSON.stringify(seen.github[0]).includes("Vance"));
  assert.equal((await startTrade(token))[0], 409);                                        // one running a manager
  const [s2, j] = await jsonOf(await getJob(b.job.id));
  assert.equal(s2, 200); assert.deepEqual(j, { id: b.job.id, manager: "Marcus", moves: TRADE, kind: "trade" });
  // the engine refuses it: given back
  [s] = await jsonOf(await postResult({ job: b.job.id, verdict: "refused",
    summary: "A pick is traded only for a pick, in equal numbers each way (LEAGUE_RULES \"Traded draft picks\")." }));
  assert.equal(s, 200); assert.equal(job(b.job.id).state, "refused"); assert.equal(usage().pricings, 0);
});

test("a trade's timeout is 7 minutes: running at 6, failed and given back after 7", async () => {
  const token = await signUp();
  fakeNet();
  const [, b] = await startTrade(token);
  env.DB.raw.prepare("UPDATE price_jobs SET created = created - ?").run(PRICE_TIMEOUT_S + 60);       // 6 minutes
  let [, st] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.equal(st.jobs[0].state, "pending"); assert.equal(st.jobs[0].kind, "trade");
  assert.equal((await getJob(b.job.id)).status, 200);
  env.DB.raw.prepare("UPDATE price_jobs SET created = created - ?").run(TRADE_TIMEOUT_S - PRICE_TIMEOUT_S);   // 7 min + 1
  [, st] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  assert.equal(st.jobs[0].state, "failed"); assert.deepEqual(st.pricings, { used: 0, cap: 3, left: 3 });
  assert.equal((await postResult({ job: b.job.id, verdict: "answered", summary: "late" })).status, 409);
});

test("end to end with a fake runner: propose, tap, fetch, result, the GM's read (uncounted), the ack", async () => {
  const token = await signUp();
  await withSnapshot();
  let { ev } = await askTrade(token, { trade: TRADE, why: "x" });
  const p = ev.find((e) => e.event === "propose").data;
  fakeNet();
  const [, b] = await jsonOf(await call("/price", { manager: "Marcus", token, chat_id: CHAT, moves: p.moves, pid: p.pid, kind: "trade" }));
  // the runner (scripts/ask.py gm-price): fetch by id, price, post
  const [, j] = await jsonOf(await getJob(b.job.id));
  assert.equal(j.kind, "trade");
  const summary = "Trade priced, from Mon 12-14: Marcus trade Dana: ...\nPicks aren't in the odds above.";
  const [s] = await jsonOf(await postResult({ job: j.id, verdict: "answered", summary, result: { kind: "trade", card: CARD_JSON },
    run: "the 12:07 AM nightly run on Tue 12-08" }));
  assert.equal(s, 200); assert.equal(job(j.id).state, "done"); assert.equal(usage().pricings, 1);
  const [, st] = await jsonOf(await call("/price_status", { manager: "Marcus", token }));
  const done = st.jobs.find((x) => x.id === j.id);
  assert.equal(done.kind, "trade"); assert.deepEqual(done.result.result.card, CARD_JSON);
  const card = tradeResultCard(done.result, done.moves, done.pid, done.id);
  assert.equal(card.trade.rows[0].cells[0].v, "31.0% → 29.8%");
  const seen = fakeNet({ rounds: [[start(10), ...textBlock(0, "You give up 1.2 points of title odds."), ...end("end_turn")]] });
  const ev2 = await events(await call("/chat", { manager: "Marcus", token, turns: [], price_read: j.id }));
  await Promise.all(waits);
  assert.equal(ev2.at(-1).event, "done");
  const sent = seen.anthropic[0].messages.at(-1).content;
  assert.match(sent, /Trade: Marcus trade Dana/); assert.match(sent, /Picks aren't in the odds above/);
  assert.equal(usage().messages, 1);                       // the question counted; the read didn't
  assert.deepEqual((await jsonOf(await call("/price_ack", { manager: "Marcus", token, job: j.id })))[1], { acked: true });
  assert.equal(job(j.id).moves, null); assert.equal(job(j.id).result, null);
});
