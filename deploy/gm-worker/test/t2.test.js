// T2 (claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_2026-12-10.md): trade offers between managers through their GMs.
// Send (from his own priced trade job only; a forged sender or receiver is never used), the receiver's view (priced
// from his side, free), the free re-price (never his counter), counters (the counterer's pricing; unlimited; the
// answered offer closes, linked), Withdraw / Decline, Accept (the engine's re-check first, never shown as a pricing;
// refused keeps it open; a record only), expiry and the deadline, TRADES_LIVE false / true / a list, the migration on a
// 0005 database, PRIVACY SENTINELS for the other two managers (routes, prompts, logs), and the page's pure parts.
// The harness is g2.test.js's. Made-up league (Marcus, Tyler, Dana, Jordan); GitHub and Anthropic are fakes.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, leagueDay, buildRequest } from "../src/index.js";
import { tradesLive, partiesOf, pairOf, expiryOf, dayEndSec, pacificDay, deadlineOf, offerView, OfferRefused, TRADES_RULES,
  offersText, agreedText } from "../src/offers.js";
import { managerBlock } from "../src/prompt.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { cardTurn, parseCard, cardText, resultCard, tradeResultCard, KINDS } from "../public/pricing.js";
import { offersSummary, offerCardView, sendView, offerCard, partnerOf, openFrom, ACCEPTED_NOTE } from "../public/offers.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const MIG6 = readFileSync(new URL("../migrations/0006_offers.sql", import.meta.url), "utf8");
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

// ------------------------------------------------------------------ a calendar around today (the league clock)
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (day, n) => { const d = new Date(`${day}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const TODAY = pacificDay(Date.now());
const MON0 = (() => { let d = TODAY; while (new Date(`${d}T12:00:00Z`).getUTCDay() !== 1) d = addDays(d, -1); return d; })();
const WEEKS = Object.fromEntries([0, 1, 2, 3, 4, 5].map((i) => [String(8 + i), [addDays(MON0, 7 * i), addDays(MON0, 7 * i + 6)]]));
const AFTER = Object.values(WEEKS).map((w) => w[0]).filter((d) => d > TODAY);
const UNTIL = AFTER[1];                                  // the second window day after today
const DEADLINE = addDays(TODAY, 80);
function snapOf(over = {}) {
  return { schema: 1, built_at: new Date(Date.now() - 3600e3).toISOString(), run: { id: "gh-1-1", label: "the 6:04 AM run" },
    league: { week: 8, move: { kind: "chat", effective: AFTER[0], budget_week: 8, weeks: [9, 10] }, weeks: WEEKS,
      trade_deadline: DEADLINE, ...(over.league || {}) },
    teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} }, ...(over.top || {}) };
}

let env, waits, logs, keepConsole;
const ctx = { waitUntil: (p) => waits.push(p) };
beforeEach(() => {
  env = { DB: d1(), KV: kv(), MANAGERS: MGRS.join(","), MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40",
    DAILY_PRICINGS: "3", ANTHROPIC_API_KEY: "sk-test-key", UPLOAD_TOKEN: "up-test-token",
    GITHUB_DISPATCH_TOKEN: "ghp-test-dispatch", GITHUB_REPO: "nickrolen/newsletter-state", GITHUB_WORKFLOW: "ask.yml",
    GITHUB_REF: "main", TRADES_LIVE: "true" };
  waits = [];
  logs = [];
  keepConsole = { log: console.log, error: console.error, warn: console.warn, info: console.info };
  for (const k of Object.keys(keepConsole)) console[k] = (...a) => { logs.push(a.map(String).join(" ")); };
});
afterEach(() => { Object.assign(console, keepConsole); });

async function call(path, body, { origin = "https://gm.test", headers = {}, method = "POST" } = {}) {
  const h = { "Content-Type": "application/json", "CF-Connecting-IP": "198.51.100.7", ...headers };
  if (origin) h.Origin = origin;
  const text = method === "GET" ? undefined : JSON.stringify(body);
  if (text !== undefined) h["Content-Length"] = String(Buffer.byteLength(text));
  return worker.fetch(new Request(`https://gm.test${path}`, { method, headers: h, body: text }), env, ctx);
}
const jsonOf = async (r) => [r.status, await r.json()];
const runner = { origin: null, headers: { Authorization: "Bearer up-test-token" } };
const getJob = async (id) => jsonOf(await call(`/price_job/${id}`, null, { ...runner, method: "GET" }));
const postResult = async (b) => jsonOf(await call("/price_result", b, runner));
const putSnap = async (s = snapOf()) => { const [st] = await jsonOf(await call("/snapshot", s, runner)); assert.equal(st, 200); };

const TOK = {};
async function signUp(manager) {
  const code = `${manager.toUpperCase().padEnd(4, "X").slice(0, 4)}-M9XA-3PD8`;
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const { token } = await deriveKeys("correct horse battery " + manager, salt, 1000);
  const [s] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: token }));
  assert.equal(s, 200);
  TOK[manager] = token;
  return token;
}
const as = (m, body = {}) => ({ manager: m, token: TOK[m], ...body });
async function everyone() { for (const m of MGRS) await signUp(m); }

// GitHub and Anthropic, faked
function fakeNet({ github = 204, rounds = [] } = {}) {
  const seen = { github: [], anthropic: [] };
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith("https://api.github.com/")) {
      seen.github.push({ url: String(url), body: JSON.parse(init.body) });
      const st = typeof github === "function" ? github() : github;
      return new Response(st === 204 ? null : JSON.stringify({ message: "x" }), { status: st });
    }
    seen.anthropic.push(JSON.parse(init.body));
    const ev = rounds[Math.min(seen.anthropic.length - 1, rounds.length - 1)] || [];
    const text = ev.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
    return new Response(new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(text)); c.close(); } }),
      { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  return seen;
}
const ANSWER = [{ type: "message_start", message: { usage: { input_tokens: 5, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, output_tokens: 1 } } },
  { type: "content_block_start", index: 0, content_block: { type: "text", text: "" } },
  { type: "content_block_delta", index: 0, delta: { type: "text_delta", text: "OK." } }, { type: "content_block_stop", index: 0 },
  { type: "message_delta", delta: { stop_reason: "end_turn" }, usage: { output_tokens: 3 } }, { type: "message_stop" }];
async function promptOf(seen, m) {
  const r = await call("/chat", as(m, { message: "Anything new?", chat_id: CHAT }));
  assert.equal(r.status, 200);
  await r.text();
  await Promise.all(waits);
  return seen.anthropic.at(-1).system.map((b) => b.text).join("\n");
}

const usage = (m) => env.DB.raw.prepare("SELECT * FROM usage WHERE manager = ? AND day = ?").get(m, leagueDay()) || {};
const job = (id) => env.DB.raw.prepare("SELECT * FROM price_jobs WHERE id = ?").get(id);
const offerRow = (id) => env.DB.raw.prepare("SELECT * FROM offers WHERE id = ?").get(id);
const CHAT = "AAAAAAAAAAAAAAAAAAAAAA";

const SENT = "Zed Sentinelle";                       // the privacy sentinels: a player and a price
const SENT_NUM = "73.7% → 41.9%";
const TRADE = `Marcus trade Dana: gives ${SENT}, 2027 1st; gets 2027 1st (Dana)`;
const cellsM = [{ v: SENT_NUM, d: "−31.8%", dir: "down", noise: "" }, { v: "18.4% → 20.1%", d: "+1.7%", dir: "up", noise: "" }];
const CARD = { head: "Trade priced", from: "from Mon 12-14", cols: ["Marcus", "Dana"],
  sides: [`Marcus gets Dana's 2027 1st`, `Dana gets Marcus's 2027 1st + ${SENT}`], drops: [],
  rows: [{ k: "title", label: "Title odds", cells: cellsM }], picks: [], foot: ["Priced on the 12:07 AM nightly run · 20,000 sims"] };
const CARD_P = { ...CARD, cols: ["Dana", "Marcus"], sides: [...CARD.sides].reverse(),
  rows: [{ k: "title", label: "Title odds", cells: [...cellsM].reverse() }] };
const SUMMARY = `Trade priced, from Mon 12-14: ${TRADE}\nTitle odds ${SENT_NUM}`;
const SUMMARY_P = `Trade priced, from Mon 12-14: ${TRADE}\n(Dana's side) Title odds ${SENT_NUM}`;

// His trade, priced (the runner's result) and delivered (acked): its job id.
async function priced(m, trade = TRADE, { card = CARD, partner = CARD_P } = {}) {
  const [s, b] = await jsonOf(await call("/price", as(m, { chat_id: CHAT, moves: trade, kind: "trade" })));
  assert.equal(s, 200, JSON.stringify(b));
  const id = b.job.id;
  assert.equal((await getJob(id))[0], 200);
  const [s2] = await postResult({ job: id, verdict: "answered", summary: SUMMARY,
    result: { kind: "trade", card, card_partner: partner, summary_partner: SUMMARY_P }, run: "the 12:07 AM nightly run on Thu 12-10" });
  assert.equal(s2, 200);
  assert.equal((await jsonOf(await call("/price_ack", as(m, { job: id }))))[0], 200);
  return id;
}
const send = async (m, jid, extra = {}) => jsonOf(await call("/offer_send", as(m, { job: jid, ...extra })));
const status = async (m) => (await jsonOf(await call("/offer_status", as(m))))[1];
const newer = async () => { await new Promise((r) => setTimeout(r, 15)); return new Date().toISOString(); };   // a run since
const act = async (path, m, oid, extra = {}) => jsonOf(await call(path, as(m, { offer: oid, ...extra })));

// ------------------------------------------------------------------ the pure parts

test("TRADES_LIVE: false, true, a list (both sides on it)", () => {
  for (const [v, m, want] of [["false", "Marcus", false], ["", "Marcus", false], [undefined, "Marcus", false], ["true", "Tyler", true],
    ["TRUE", "Tyler", true], ["Marcus,Dana", "Marcus", true], ["Marcus, Dana", "Dana", true], ["Marcus,Dana", "Tyler", false],
    ["Marcus", null, false]]) assert.equal(tradesLive({ TRADES_LIVE: v }, m), want, `${v} ${m}`);
});

test("the trade's two managers come from its head; the pair is sorted", () => {
  assert.deepEqual(partiesOf(MGRS, "dana TRADES marcus: gives A; gets B"), ["Dana", "Marcus"]);
  assert.throws(() => partiesOf(MGRS, "Marcus trade Bob: gives A; gets B"), OfferRefused);
  assert.throws(() => partiesOf(MGRS, "Marcus: +A"), OfferRefused);
  assert.equal(pairOf("Marcus", "Dana"), pairOf("Dana", "Marcus"));
});

test("expiry: the end of the second window day after it was sent, never past the deadline; Pacific, DST included", () => {
  assert.equal(dayEndSec("2026-12-28"), Date.UTC(2026, 11, 29, 8) / 1000);          // PST
  assert.equal(dayEndSec("2027-03-14"), Date.UTC(2027, 2, 15, 7) / 1000);           // the day DST starts: PDT after
  assert.equal(dayEndSec("2026-11-01"), Date.UTC(2026, 10, 2, 8) / 1000);           // the day DST ends
  const s = snapOf();
  assert.deepEqual(expiryOf(s), { until: UNTIL, expires: dayEndSec(UNTIL) });
  // sent on a window Monday (the window open): that day isn't "after"; the 14-day week has one window
  const wk = { "7": ["2026-11-30", "2026-12-13"], "8": ["2026-12-14", "2026-12-20"], "9": ["2026-12-21", "2026-12-27"], "10": ["2026-12-28", "2027-01-03"] };
  const at = (day) => Date.parse(`${day}T20:00:00Z`);
  const sw = { league: { weeks: wk, trade_deadline: "2027-03-04" } };
  assert.equal(expiryOf(sw, at("2026-12-10")).until, "2026-12-21");
  assert.equal(expiryOf(sw, at("2026-12-14")).until, "2026-12-28");
  assert.equal(expiryOf(sw, at("2026-12-02")).until, "2026-12-21");                  // 12-07 is no window (week 7: 14 days)
  assert.equal(expiryOf({ league: { weeks: wk, trade_deadline: "2026-12-18" } }, at("2026-12-10")).until, "2026-12-18");
  assert.equal(expiryOf({ league: { weeks: wk, trade_deadline: "2027-03-04" } }, at("2026-12-22")).until, "2027-03-04");  // one window left
  assert.throws(() => expiryOf({ league: { weeks: wk } }), /trade deadline yet/);
  assert.throws(() => expiryOf({ league: { trade_deadline: "2027-03-04" } }), /week calendar/);
  assert.throws(() => deadlineOf({ league: { trade_deadline: "soon" } }), OfferRefused);
});

test("offerView: the sender sees his card; the receiver his side (card_partner) or his re-price; moved after a newer run", () => {
  const pr = JSON.stringify({ verdict: "answered", summary: "s", result: { card: CARD, card_partner: CARD_P }, run: "r", priced_at: "2026-12-10T20:00:00Z" });
  const r = { id: "O", sender: "Marcus", receiver: "Dana", trade: TRADE, state: "open", job: "J", priced: pr, until: "2026-12-21" };
  assert.deepEqual(offerView(r, "Marcus").card.cols, ["Marcus", "Dana"]);
  const v = offerView(r, "Dana", "2026-12-10T19:00:00Z");
  assert.deepEqual(v.card.cols, ["Dana", "Marcus"]); assert.equal(v.job, null); assert.equal(v.moved, false); assert.equal(v.mine, false);
  assert.equal(offerView(r, "Dana", "2026-12-10T21:00:00Z").moved, true);
  assert.equal(offerView(r, "Marcus", "2026-12-10T21:00:00Z").moved, false);                    // only the receiver re-prices
  const rp = JSON.stringify({ verdict: "answered", summary: "s2", result: { card: { ...CARD_P, head: "re" } }, priced_at: "2026-12-10T22:00:00Z" });
  const v2 = offerView({ ...r, repriced: rp }, "Dana", "2026-12-10T21:00:00Z");
  assert.equal(v2.card.head, "re"); assert.equal(v2.repriced, true); assert.equal(v2.moved, false);
  assert.equal(offerView({ ...r, repriced: rp }, "Marcus").card.head, "Trade priced");           // never the receiver's re-price
  // an engine before T2 had no card_partner: the sender's card
  const old = JSON.stringify({ verdict: "answered", result: { card: CARD }, priced_at: "2026-12-10T20:00:00Z" });
  assert.deepEqual(offerView({ ...r, priced: old }, "Dana").card.cols, ["Marcus", "Dana"]);
});

test("the GM's texts: his offers with the numbers only while open; agreed trades with no prices", () => {
  const pr = JSON.stringify({ summary: "MARCUS SIDE", result: { summary_partner: "DANA SIDE" }, run: "the 12:07 AM run" });
  const rows = [{ sender: "Marcus", receiver: "Dana", trade: TRADE, state: "open", until: "2026-12-21", priced: pr },
    { sender: "Dana", receiver: "Marcus", trade: "Dana trade Marcus: gives A; gets B", state: "declined", priced: pr }];
  const d = offersText(rows, "Dana");
  assert.match(d, /Received from Marcus \(open, open until Mon 12-21\)/); assert.match(d, /DANA SIDE/); assert.ok(!d.includes("MARCUS SIDE"));
  assert.match(d, /Sent to Marcus \(declined\)/);
  const m = offersText(rows, "Marcus");
  assert.match(m, /Sent to Dana/); assert.match(m, /MARCUS SIDE/);
  assert.equal(offersText([], "Tyler"), "His trade offers: none open.");
  const a = agreedText([{ sender: "Marcus", receiver: "Dana", trade: TRADE, accepted_at: "2026-12-12T03:00:00.000Z" }]);
  assert.match(a, /^Agreed trades/); assert.match(a, /Marcus and Dana agreed on Sat 12-12: Marcus trade Dana/);
  assert.equal(agreedText([]), "");
  assert.match(TRADES_RULES, /only HIS tap sends it/); assert.match(TRADES_RULES, /Accept is a record only/);
  // the block is unchanged when there's nothing to say (trades off and nothing agreed)
  assert.equal(managerBlock("Marcus", "2026-12-10", null, 2, "", ""), managerBlock("Marcus", "2026-12-10", null, 2, "", "", ""));
});

test("V5 decision 13: a moves pricing card draws the engine's team status line, only when set", () => {
  const line = "Team status: Rebuild (it changes Advice's picks and which of your keepers Advice protects; not these numbers).";
  const c = resultCard({ verdict: "answered", result: { total: {}, steps: [], status_line: line } }, "Marcus: +A -B");
  assert.equal(c.status, line);
  assert.ok(!("status" in resultCard({ verdict: "answered", result: { total: {}, steps: [] } }, "Marcus: +A -B")));
  assert.equal(parseCard(cardTurn(c)).status, line);
  const app = readFileSync(new URL("../public/app.js", import.meta.url), "utf8");
  assert.match(app, /if \(c\.status\) box\.append\(el\("p", "psm", c\.status\)\)/);
});

test("the page's pure parts: the line, the cards' states, Send (and as a counter), the chat card", () => {
  const v = (o) => ({ id: "O1", mine: false, from: "Marcus", to: "Dana", trade: TRADE, state: "open", until: "2026-12-21",
    card: CARD_P, priced_at: "2026-12-10T20:41:00Z", moved: false, repricing: false, repriced: false, ...o });
  assert.equal(offersSummary([]), null);
  assert.equal(offersSummary([v(), v({ id: "O2", mine: true, from: "Dana", to: "Tyler" })]), "Trade offers · 1 from Marcus · 1 sent");
  assert.equal(offersSummary([v({ state: "declined" })]), "Trade offers · 1 recent");
  let c = offerCardView(v());
  assert.equal(c.head, "Trade offer from Marcus"); assert.deepEqual(c.buttons, ["decline", "counter", "accept"]);
  assert.match(c.note, /^Open until Mon 12-21$/); assert.match(c.sub, /^Priced by Marcus at 12:41 PM, shown from your side$/);
  c = offerCardView(v({ moved: true }));
  assert.deepEqual(c.buttons, ["reprice", "decline", "counter", "accept"]); assert.match(c.note, /A newer run came since it was priced\./);
  assert.deepEqual(offerCardView(v({ moved: true, repricing: true })).buttons, ["decline", "counter", "accept"]);
  assert.match(offerCardView(v({ repriced: true })).sub, /^Re-priced from your side at .* \(free\)$/);
  assert.deepEqual(offerCardView(v({ mine: true })).buttons, ["withdraw"]);
  assert.equal(offerCardView(v({ mine: true })).head, "Sent to Dana");
  const ac = offerCardView(v({ state: "accepted", accepted_at: "2026-12-12T20:00:00Z" }));
  assert.equal(ac.head, "Accepted 12-12"); assert.equal(ac.note, ACCEPTED_NOTE); assert.equal(ac.tone, "ok");
  assert.match(ACCEPTED_NOTE, /Do it on Yahoo and post it in the group chat; it takes effect the Monday after\.$/);
  for (const [st, head] of [["declined", "Declined"], ["countered", "Countered"], ["withdrawn", "Withdrawn"], ["expired", "Expired"]]) {
    const x = offerCardView(v({ state: st }));
    assert.equal(x.head, head); assert.deepEqual(x.buttons, []); assert.equal(x.table, null);
  }
  assert.equal(offerCardView(v({ state: "accepting" })).spin, true);
  // Send under his own trade card
  const card = { kind: "result", trade: CARD, job: "J1", moves: TRADE };
  assert.equal(sendView(card, [], false, "Marcus"), null);                                         // not live
  assert.equal(sendView({ ...card, offer: "O1" }, [], true, "Marcus"), null);                      // a re-price
  assert.equal(sendView(card, [], true, "Marcus").label, "Send to Dana");
  assert.equal(sendView({ ...card, moves: "Dana trade Marcus: gives A; gets B" }, [v()], true, "Dana").label,
    "Send to Marcus as your counter");
  const sent = sendView(card, [v({ mine: true, job: "J1" })], true, "Marcus");
  assert.equal(sent.label, null); assert.deepEqual(sent.buttons, ["withdraw"]); assert.match(sent.line, /^Sent to Dana · open until Mon 12-21$/);
  assert.equal(partnerOf(TRADE, "Dana"), "Marcus"); assert.equal(partnerOf(TRADE, "Tyler"), null);
  assert.equal(openFrom([v()], "Marcus").id, "O1"); assert.equal(openFrom([v({ state: "declined" })], "Marcus"), null);
  // the chat card: a card kind, stored like every card, read by the GM as text
  assert.ok(KINDS.includes("offer"));
  const oc = parseCard(cardTurn(offerCard(v())));
  assert.deepEqual(oc, { kind: "offer", oid: "O1", from: "Marcus", trade: TRADE });
  assert.equal(cardText(oc), `[Trade offer from Marcus: ${TRADE}]`);
  const rc = tradeResultCard({ result: { card: CARD_P } }, TRADE, null, "J2", "O1");
  assert.equal(rc.offer, "O1");
  assert.match(cardText(rc), /^\[Engine price of the trade Marcus trade Dana: .* \(the offer he received, re-priced from his side, free\)/);
});

test("migration 0006 on a 0005 database: idempotent, and the same table and indexes as schema.sql", () => {
  const cut = SCHEMA.indexOf("-- T2 (12-10): trade offers"), end = SCHEMA.indexOf("-- GT1 (claude/GM_TOOLS_DESIGN");
  assert.ok(cut > 0 && end > cut);
  const before = new DatabaseSync(":memory:");
  before.exec(SCHEMA.slice(0, cut) + SCHEMA.slice(end));
  before.prepare("INSERT INTO price_jobs (id, manager, state, created, day) VALUES ('j', 'Marcus', 'done', 1, 'd')").run();
  assert.equal(before.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name = 'offers'").get().n, 0);
  before.exec(MIG6);
  before.exec(MIG6);                                        // a second run changes nothing
  const fresh = new DatabaseSync(":memory:");
  fresh.exec(SCHEMA);
  const shape = (d) => d.prepare("SELECT type, name, sql FROM sqlite_master WHERE tbl_name = 'offers' ORDER BY name").all()
    .map((x) => [x.type, x.name, String(x.sql).replace(/\s+/g, " ")]);
  assert.deepEqual(shape(before), shape(fresh));
  assert.equal(shape(fresh).length, 8);                     // the table, its 2 autoindexes (id, job) and 5 indexes
  assert.equal(before.prepare("SELECT COUNT(*) n FROM price_jobs").get().n, 1);   // nothing lost
  // one open offer a pair (open or accepting), any number closed
  const ins = (id, state) => fresh.prepare("INSERT INTO offers (id, sender, receiver, pair, trade, job, state, created, until, expires) "
    + "VALUES (?, 'Marcus', 'Dana', 'Dana|Marcus', 't', ?, ?, 1, 'd', 1)").run(id, `job-${id}`, state);
  ins("a", "declined"); ins("b", "countered"); ins("c", "open");
  assert.throws(() => ins("d", "accepting"), /UNIQUE/);
});

// ------------------------------------------------------------------ send

test("Send: his own priced trade job only; the text and price are the job's, the receiver the trade's; forgeries refused", async () => {
  await everyone(); await putSnap();
  const seen = fakeNet();
  const jid = await priced("Marcus");
  assert.equal(job(jid).moves, TRADE, "while trades are live a trade's text stays past the ack");
  // another manager can't send his job; a body naming someone else changes nothing
  assert.equal((await send("Dana", jid))[0], 404);
  const [s, b] = await send("Marcus", jid, { to: "Tyler", from: "Jordan", trade: "Jordan trade Tyler: gives X; gets Y", sender: "Dana" });
  assert.equal(s, 200, JSON.stringify(b));
  const o = offerRow(b.offer.id);
  assert.equal(o.sender, "Marcus"); assert.equal(o.receiver, "Dana"); assert.equal(o.trade, TRADE); assert.equal(o.state, "open");
  assert.equal(JSON.parse(o.priced).result.card_partner.cols[0], "Dana");
  assert.equal(o.until, UNTIL); assert.equal(o.expires, dayEndSec(UNTIL));
  assert.equal(job(jid).moves, null); assert.equal(job(jid).result, null);                 // its text went into the offer
  assert.deepEqual(b.offer.card.cols, ["Marcus", "Dana"]); assert.equal(b.offer.job, jid); assert.equal(b.offer.mine, true);
  // one offer per priced trade
  assert.match((await send("Marcus", jid))[1].error, /already sent/);
  // a forged token: no
  assert.equal((await jsonOf(await call("/offer_send", { manager: "Dana", token: TOK.Marcus, job: jid })))[0], 401);
  // only a priced trade: a moves pricing, a refused one, a running one
  const [, pm] = await jsonOf(await call("/price", as("Tyler", { chat_id: CHAT, moves: "Tyler: +A -B" })));
  await getJob(pm.job.id);
  assert.equal((await send("Tyler", pm.job.id))[0], 409);                                   // still running
  await postResult({ job: pm.job.id, verdict: "answered", summary: "s", result: { steps: [] } });
  assert.match((await send("Tyler", pm.job.id))[1].error, /only a trade|over a day old/);
  const [, pr] = await jsonOf(await call("/price", as("Jordan", { chat_id: CHAT, moves: "Jordan trade Tyler: gives A; gets B", kind: "trade" })));
  await getJob(pr.job.id);
  await postResult({ job: pr.job.id, verdict: "refused", summary: "A pick is traded only for a pick" });
  assert.equal((await send("Jordan", pr.job.id))[0], 409);
  // a pricing more than a day old has no text left (the sweep's): price it again
  const j2 = await priced("Tyler", "Tyler trade Jordan: gives A; gets B");
  env.DB.raw.prepare("UPDATE price_jobs SET finished = finished - 86401 WHERE id = ?").run(j2);
  assert.match((await send("Tyler", j2))[1].error, /over a day old/);
  // GitHub only ever got workflow dispatches with the job id
  assert.ok(seen.github.every((g) => g.url.endsWith("/dispatches") && Object.keys(g.body.inputs).join() === "job"));
});

test("TRADES_LIVE false: no offers, no routes, and a trade's text goes at the ack as before; a list: both sides on it", async () => {
  await everyone(); await putSnap();
  fakeNet();
  env.TRADES_LIVE = "false";
  const jid = await priced("Marcus");
  assert.equal(job(jid).moves, null, "off: the ack deletes the plain text, as GP1");
  assert.deepEqual(await status("Marcus"), { live: false, offers: [] });
  for (const path of ["/offer_send", "/offer_withdraw", "/offer_decline", "/offer_accept", "/offer_reprice", "/offer_seen"]) {
    const [s] = await jsonOf(await call(path, as("Marcus", { job: jid, offer: "OOOOOOOOOOOOOOOOOOOOOO", chat_id: CHAT })));
    assert.equal(s, 403, path);
  }
  env.TRADES_LIVE = "Marcus";
  const j2 = await priced("Marcus");
  const [s, b] = await send("Marcus", j2);
  assert.equal(s, 403); assert.match(b.error, /Dana's GM doesn't take trade offers yet/);
  env.TRADES_LIVE = "Marcus,Dana";
  assert.equal((await send("Marcus", j2))[0], 200);
  assert.equal((await status("Dana")).offers.length, 1);
  assert.deepEqual(await status("Tyler"), { live: false, offers: [] });
});

// ------------------------------------------------------------------ the receiver: free, from his side

test("the receiver sees it from his side, free; Re-price only after a newer run, and it never touches his counter", async () => {
  await everyone(); await putSnap();
  const seen = fakeNet();
  const [, b] = await send("Marcus", await priced("Marcus"));
  const oid = b.offer.id;
  let d = (await status("Dana")).offers;
  assert.equal(d.length, 1);
  assert.deepEqual(d[0].card.cols, ["Dana", "Marcus"]); assert.equal(d[0].mine, false); assert.equal(d[0].job, null);
  assert.equal(d[0].moved, false); assert.equal(d[0].posted, false);
  assert.equal(usage("Dana").pricings ?? 0, 0);
  assert.match((await act("/offer_reprice", "Dana", oid, { chat_id: CHAT }))[1].error, /no newer run/);
  assert.equal((await act("/offer_reprice", "Marcus", oid, { chat_id: CHAT }))[0], 403);
  // a newer run: Re-price (free)
  await putSnap({ ...snapOf(), built_at: await newer() });
  d = (await status("Dana")).offers;
  assert.equal(d[0].moved, true);
  const n0 = seen.github.length;
  const [s, r] = await act("/offer_reprice", "Dana", oid, { chat_id: CHAT });
  assert.equal(s, 200, JSON.stringify(r));
  assert.equal(r.job.offer, oid); assert.equal(r.offer.repricing, true);
  assert.equal(job(r.job.id).counted, 0); assert.equal(usage("Dana").pricings ?? 0, 0, "free: his day's pricings never move");
  assert.deepEqual(seen.github[n0].body.inputs, { job: r.job.id });
  assert.equal((await act("/offer_reprice", "Dana", oid, { chat_id: CHAT }))[0], 409);           // one at a time
  const [, jb] = await getJob(r.job.id);
  assert.deepEqual(jb, { id: r.job.id, manager: "Dana", moves: TRADE, kind: "trade" });        // priced as Dana: his side
  const ps = (await jsonOf(await call("/price_status", as("Dana"))))[1];
  assert.equal(ps.jobs.length, 1); assert.equal(ps.jobs[0].offer, oid);                          // it lands in his chat
  assert.equal(ps.pricings.left, 3);
  const mine = { ...CARD_P, head: "Dana's own re-price" };
  await new Promise((r) => setTimeout(r, 15));
  await postResult({ job: r.job.id, verdict: "answered", summary: "re", result: { kind: "trade", card: mine }, run: "the 9:00 AM run" });
  d = (await status("Dana")).offers;
  assert.equal(d[0].card.head, "Dana's own re-price"); assert.equal(d[0].repriced, true); assert.equal(d[0].moved, false);
  assert.equal((await status("Marcus")).offers[0].card.head, "Trade priced");                   // the sender keeps his own
  assert.equal(usage("Dana").pricings ?? 0, 0);
  // a re-price that fails gives nothing "back": it never counted
  await putSnap({ ...snapOf(), built_at: await newer() });
  const [, r2] = await act("/offer_reprice", "Dana", oid, { chat_id: CHAT });
  await getJob(r2.job.id);
  await postResult({ job: r2.job.id, verdict: "error", summary: "boom" });
  assert.equal(usage("Dana").pricings ?? 0, 0);
  assert.equal((await status("Dana")).offers[0].card.head, "Dana's own re-price");
});

test("the receiver's page puts the offer in one chat, once", async () => {
  await everyone(); await putSnap(); fakeNet();
  const [, b] = await send("Marcus", await priced("Marcus"));
  assert.equal((await act("/offer_seen", "Marcus", b.offer.id, { chat_id: CHAT }))[1].seen, false);   // not his to see
  assert.equal((await act("/offer_seen", "Dana", b.offer.id, { chat_id: CHAT }))[1].seen, true);
  assert.equal((await act("/offer_seen", "Dana", b.offer.id, { chat_id: "BBBBBBBBBBBBBBBBBBBBBB" }))[1].seen, false);
  assert.equal((await status("Dana")).offers[0].posted, true);
});

// ------------------------------------------------------------------ counters, withdraw, decline

test("Counter: a new priced trade on the counterer's count; the offer it answers closes, linked; unlimited rounds", async () => {
  await everyone(); await putSnap(); fakeNet();
  const [, b1] = await send("Marcus", await priced("Marcus"));
  assert.equal(usage("Marcus").pricings, 1);
  const c1 = "Dana trade Marcus: gives 2027 1st; gets Zed Sentinelle, 2027 1st (Marcus)";
  const j2 = await priced("Dana", c1);
  assert.equal(usage("Dana").pricings, 1, "the counter costs the counterer one");
  const [s2, b2] = await send("Dana", j2, { counter: b1.offer.id });
  assert.equal(s2, 200, JSON.stringify(b2));
  let o1 = offerRow(b1.offer.id), o2 = offerRow(b2.offer.id);
  assert.equal(o1.state, "countered"); assert.equal(o1.countered_by, o2.id); assert.equal(o2.parent, o1.id);
  assert.equal(o2.sender, "Dana"); assert.equal(o2.receiver, "Marcus");
  // Marcus's page: his first offer reads Countered; her counter is his to answer
  const m = (await status("Marcus")).offers;
  assert.deepEqual(m.map((v) => [v.mine, v.state]), [[false, "open"], [true, "countered"]]);
  assert.equal(offerCardView(m[1]).note, "Dana sent a counter: it's under Trade offers.");
  // round three
  const [s3, b3] = await send("Marcus", await priced("Marcus", "Marcus trade Dana: gives Zed Sentinelle; gets 2027 2nd (Dana), Ava Lin"), { counter: o2.id });
  assert.equal(s3, 200);
  assert.equal(offerRow(o2.id).state, "countered"); assert.equal(offerRow(b3.offer.id).parent, o2.id);
  assert.equal(usage("Marcus").pricings, 2);
  // his own offer still open: he withdraws first; withdrawing the countered one: no
  const [s4, e4] = await send("Marcus", await priced("Marcus", "Marcus trade Dana: gives Ava Lin; gets Bo Fry"));
  assert.equal(s4, 409); assert.match(e4.error, /your offer to Dana is still open: withdraw it first/);
  assert.equal((await act("/offer_withdraw", "Marcus", b1.offer.id))[0], 409);
});

test("Withdraw (the sender) and Decline (the receiver): open only, the right side only", async () => {
  await everyone(); await putSnap(); fakeNet();
  const [, b] = await send("Marcus", await priced("Marcus"));
  assert.equal((await act("/offer_withdraw", "Dana", b.offer.id))[0], 403);
  assert.equal((await act("/offer_decline", "Marcus", b.offer.id))[0], 403);
  const [s, w] = await act("/offer_withdraw", "Marcus", b.offer.id);
  assert.equal(s, 200); assert.equal(w.offer.state, "withdrawn");
  assert.equal((await status("Dana")).offers[0].state, "withdrawn");
  assert.match((await act("/offer_decline", "Dana", b.offer.id))[1].error, /withdrawn/);
  const [, b2] = await send("Marcus", await priced("Marcus"));
  assert.equal((await act("/offer_decline", "Dana", b2.offer.id))[1].offer.state, "declined");
  assert.equal((await status("Marcus")).offers.find((v) => v.id === b2.offer.id).state, "declined");
  assert.equal(offerCardView((await status("Marcus")).offers.find((v) => v.id === b2.offer.id)).note, "Dana declined it.");
});

// ------------------------------------------------------------------ accept

test("Accept: re-checked first (never shown as a pricing, free); refused keeps it open; then Accepted, a record only", async () => {
  await everyone(); await putSnap();
  const seen = fakeNet();
  const [, b] = await send("Marcus", await priced("Marcus"));
  const oid = b.offer.id;
  assert.equal((await act("/offer_accept", "Marcus", oid))[0], 403);
  const n0 = seen.github.length;
  const [s, a] = await act("/offer_accept", "Dana", oid);
  assert.equal(s, 200, JSON.stringify(a));
  assert.equal(a.offer.state, "accepting");
  const cj = offerRow(oid).check_job;
  assert.deepEqual(seen.github[n0].body.inputs, { job: cj });
  assert.equal(job(cj).counted, 0); assert.equal(usage("Dana").pricings ?? 0, 0);
  assert.deepEqual((await jsonOf(await call("/price_status", as("Dana"))))[1].jobs, []);     // never a pricing card
  assert.equal((await act("/offer_withdraw", "Marcus", oid))[0], 409);                        // not while it's being accepted
  const [, jb] = await getJob(cj);
  assert.deepEqual(jb, { id: cj, manager: "Dana", moves: TRADE, kind: "trade_check" });
  // the world moved: refused with the engine's words, still open
  await postResult({ job: cj, verdict: "refused", summary: `${SENT} is not on Marcus's roster as of the Mon 12-14 window (he is Tyler's).` });
  let d = (await status("Dana")).offers[0];
  assert.equal(d.state, "open"); assert.match(d.reason, /^Not accepted: Zed Sentinelle is not on Marcus's roster/);
  assert.equal(job(cj).moves, null); assert.ok(job(cj).delivered);
  // again: it passes
  await act("/offer_accept", "Dana", oid);
  const cj2 = offerRow(oid).check_job;
  await getJob(cj2);
  await postResult({ job: cj2, verdict: "answered", summary: "The trade still passes every rule; it takes effect Mon 12-14.",
    result: { kind: "trade_check", ok: true, window: { week: 9, day: AFTER[0] } } });
  d = (await status("Dana")).offers[0];
  assert.equal(d.state, "accepted"); assert.ok(d.accepted_at); assert.equal(d.reason, null);
  assert.equal((await status("Marcus")).offers[0].state, "accepted");
  assert.equal(offerCardView(d).note, ACCEPTED_NOTE);
  assert.match((await act("/offer_accept", "Dana", oid))[1].error, /already accepted/);
  // a record only: no issue, no post, nothing but the dispatches (the pricing and the two checks)
  assert.ok(seen.github.every((g) => g.url.endsWith("/actions/workflows/ask.yml/dispatches")));
  assert.equal(seen.github.length, n0 + 2);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM moves").get().n, 0);
  assert.equal(usage("Dana").pricings ?? 0, 0);
});

test("Accept's re-check that never comes back gives the offer back, open", async () => {
  await everyone(); await putSnap(); fakeNet();
  const [, b] = await send("Marcus", await priced("Marcus"));
  await act("/offer_accept", "Dana", b.offer.id);
  env.DB.raw.prepare("UPDATE price_jobs SET created = created - 500 WHERE id = ?").run(offerRow(b.offer.id).check_job);
  const d = (await status("Dana")).offers[0];
  assert.equal(d.state, "open"); assert.equal(d.reason, "The check didn't come back: try Accept again.");
  // and a dispatch GitHub refuses gives it back at once
  globalThis.fetch = async () => new Response("{}", { status: 500 });
  const [s, e] = await act("/offer_accept", "Dana", b.offer.id);
  assert.equal(s, 502); assert.match(e.error, /couldn't start/);
  assert.equal((await status("Dana")).offers[0].state, "open");
});

test("the deadline: no offer sent or accepted after it; an offer never outlives it; a snapshot without it refuses", async () => {
  await everyone(); fakeNet();
  await putSnap(snapOf({ league: { trade_deadline: addDays(TODAY, -1) } }));
  const [s, e] = await send("Marcus", await priced("Marcus"));
  assert.equal(s, 409); assert.match(e.error, /trade deadline \(\d{4}-\d\d-\d\d\) has passed/);
  await putSnap(snapOf({ league: { trade_deadline: null } }));
  assert.match((await send("Marcus", await priced("Marcus")))[1].error, /doesn't carry the trade deadline/);
  await putSnap(snapOf({ league: { trade_deadline: TODAY } }));
  const [s2, b2] = await send("Marcus", await priced("Marcus"));
  assert.equal(s2, 200); assert.equal(b2.offer.until, TODAY);
  await putSnap(snapOf({ league: { trade_deadline: addDays(TODAY, -1) } }));
  assert.match((await act("/offer_accept", "Dana", b2.offer.id))[1].error, /can't be accepted/);
});

test("expiry: an unanswered offer expires at its day's end; then nothing can be done to it", async () => {
  await everyone(); await putSnap(); fakeNet();
  const [, b] = await send("Marcus", await priced("Marcus"));
  env.DB.raw.prepare("UPDATE offers SET expires = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 1, b.offer.id);
  assert.equal((await status("Dana")).offers[0].state, "expired");
  assert.match((await act("/offer_accept", "Dana", b.offer.id))[1].error, /expired/);
  // a new one may go now (no open offer between them)
  assert.equal((await send("Marcus", await priced("Marcus")))[0], 200);
  // a closed offer's prices go a day after it closes; an unaccepted one's text after 30
  env.DB.raw.prepare("UPDATE offers SET finished = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 86401, b.offer.id);
  await status("Dana");
  assert.equal(offerRow(b.offer.id).priced, null); assert.equal(offerRow(b.offer.id).trade, TRADE);
  env.DB.raw.prepare("UPDATE offers SET finished = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 31 * 86400, b.offer.id);
  await status("Dana");
  assert.equal(offerRow(b.offer.id).trade, null);
});

// ------------------------------------------------------------------ the GMs' blocks, and privacy

test("each GM's block: the rules and his own offers with their numbers; the league's agreed trades, never their prices", async () => {
  await everyone(); await putSnap();
  const seen = fakeNet({ rounds: [ANSWER] });
  const [, b] = await send("Marcus", await priced("Marcus"));
  const dana = await promptOf(seen, "Dana");
  assert.ok(dana.includes(TRADES_RULES.split("\n")[0]));
  assert.match(dana, /Received from Marcus \(open, open until /); assert.ok(dana.includes("(Dana's side) Title odds"));
  const marcus = await promptOf(seen, "Marcus");
  assert.match(marcus, /Sent to Dana \(open/); assert.ok(marcus.includes(SUMMARY));
  // the cached prefix (blocks 1 and 2) never carries an offer: only his own block does
  assert.ok(!JSON.stringify(seen.anthropic.at(-1).system.slice(0, 2)).includes(SENT));
  // off: no rules, no offers
  env.TRADES_LIVE = "false";
  const off = await promptOf(seen, "Dana");
  assert.ok(!off.includes("Trade offers to another manager") && !off.includes(SENT));
  env.TRADES_LIVE = "true";
  // accepted: every GM knows the agreed trade, never its numbers
  await act("/offer_accept", "Dana", b.offer.id);
  const cj = offerRow(b.offer.id).check_job;
  await getJob(cj);
  await postResult({ job: cj, verdict: "answered", summary: "passes", result: { kind: "trade_check", ok: true } });
  for (const m of ["Tyler", "Jordan"]) {
    const p = await promptOf(seen, m);
    assert.match(p, /Agreed trades[\s\S]*Marcus and Dana agreed on .*: Marcus trade Dana: gives Zed Sentinelle/);
    assert.ok(!p.includes("41.9"), "never the prices");
  }
  env.TRADES_LIVE = "false";                                   // still known with trades off: it's public now
  assert.match(await promptOf(seen, "Tyler"), /Agreed trades/);
});

test("PRIVACY: an open, declined or withdrawn offer never reaches the other two managers' routes, prompts or logs", async () => {
  await everyone(); await putSnap();
  const seen = fakeNet({ rounds: [ANSWER] });
  const [, b] = await send("Marcus", await priced("Marcus"));
  const oid = b.offer.id;
  const leaks = (x) => { const t = typeof x === "string" ? x : JSON.stringify(x); return t.includes("Sentinelle") || t.includes("41.9") || t.includes(oid); };
  async function sweepOthers(stage) {
    for (const m of ["Tyler", "Jordan"]) {
      for (const path of ["/offer_status", "/move_status", "/price_status", "/history", "/chats"]) {
        const [s, body] = await jsonOf(await call(path, as(m)));
        assert.equal(s, 200, `${stage} ${m} ${path}`);
        assert.ok(!leaks(body), `${stage}: ${m} ${path} carried the offer`);
      }
      for (const path of ["/offer_accept", "/offer_decline", "/offer_withdraw", "/offer_reprice", "/offer_seen"]) {
        const [s, body] = await act(path, m, oid, { chat_id: CHAT });
        assert.ok(s === 404 || (path === "/offer_seen" && s === 200 && body.seen === false), `${stage} ${m} ${path} ${s}`);
        assert.ok(!leaks(body), `${stage}: ${m} ${path}'s answer carried the offer`);
      }
      assert.ok(!leaks(await promptOf(seen, m)), `${stage}: ${m}'s prompt carried the offer`);
    }
  }
  await sweepOthers("open");
  assert.ok(leaks(await status("Dana")) && leaks(await promptOf(seen, "Dana")), "the receiver does see it");
  await act("/offer_decline", "Dana", oid);
  await sweepOthers("declined");
  const [, b2] = await send("Marcus", await priced("Marcus"));
  await act("/offer_withdraw", "Marcus", b2.offer.id);
  await sweepOthers("withdrawn");
  // the other two can't send, accept or re-price through someone else's job either
  assert.equal((await send("Tyler", offerRow(oid).job))[0], 404);
  // and nothing the Worker logged ever named it
  assert.ok(!logs.some((l) => leaks(l)), logs.join("\n"));
});
