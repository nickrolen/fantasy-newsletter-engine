// T2's click-through, without a browser (g2_page.test.js's harness): the real chat page (public/app.js) on the fake DOM
// against the real Worker, fake GitHub and Anthropic, a made-up league. Marcus prices a trade, taps "Send to Dana" (the
// offer: his job only), sees "Sent to Dana" with Withdraw; Dana opens her page: "Trade offers · 1 from Marcus" at the
// top and the offer's card in her chat, priced from HER side (Dana | Marcus), Decline / Counter / Accept; a newer run
// brings "Re-price (free)" (a pricing in her chat that uses none of hers, with no Send on it); Counter asks her GM;
// Accept checks first ("Accepting"), then "Accepted ...: do it on Yahoo"; her GM's block has it. Tyler's page shows nothing.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { makeDocument } from "./fake_dom.js";

const W = new URL("../", import.meta.url);
const worker = (await import(new URL("src/index.js", W))).default;
const { sha256, normInvite } = await import(new URL("src/index.js", W));
const { pacificDay } = await import(new URL("src/offers.js", W));
const SCHEMA = readFileSync(new URL("schema.sql", W), "utf8");

function d1() {
  const db = new DatabaseSync(":memory:"); db.exec(SCHEMA);
  const stmt = (sql, args = []) => ({ bind: (...a) => stmt(sql, a), first: async () => db.prepare(sql).get(...args) ?? null,
    all: async () => ({ results: db.prepare(sql).all(...args) }), run: async () => { db.prepare(sql).run(...args); return { success: true }; },
    _run: () => db.prepare(sql).run(...args) });
  return { raw: db, prepare: (s) => stmt(s), batch: async (ss) => { db.exec("BEGIN"); try { for (const s of ss) s._run(); db.exec("COMMIT"); } catch (e) { db.exec("ROLLBACK"); throw e; } return []; } };
}
const kvm = new Map();
const env = { DB: d1(), KV: { put: async (k, v, o = {}) => kvm.set(k, { v, m: o.metadata }), get: async (k) => kvm.get(k)?.v ?? null,
  getWithMetadata: async (k) => ({ value: kvm.get(k)?.v ?? null, metadata: kvm.get(k)?.m ?? null }) },
  MANAGERS: "Marcus,Tyler,Dana,Jordan", MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40", DAILY_PRICINGS: "3",
  ANTHROPIC_API_KEY: "k", UPLOAD_TOKEN: "up", GITHUB_DISPATCH_TOKEN: "gh", HUB_URL: "https://nickrolen.github.io/newsletter-hub/",
  TRADES_LIVE: "true" };
const ctx = { waitUntil: () => {} };
const BASE = "https://gm.test";

const sse = (evs) => new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(evs.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join(""))); c.close(); } });
const start = { type: "message_start", message: { usage: { input_tokens: 5, output_tokens: 1 } } };
const txt = (i, t) => [{ type: "content_block_start", index: i, content_block: { type: "text", text: "" } }, { type: "content_block_delta", index: i, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: i }];
const tool = (i, id, name, input) => [{ type: "content_block_start", index: i, content_block: { type: "tool_use", id, name, input: {} } }, { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input) } }, { type: "content_block_stop", index: i }];
const end = (r) => [{ type: "message_delta", delta: { stop_reason: r }, usage: { output_tokens: 9 } }];
let rounds = [], anthropic = [], github = [];

globalThis.fetch = async (url, init = {}) => {
  url = String(url);
  if (url.startsWith("https://api.github.com/")) { github.push(JSON.parse(init.body)); return new Response(null, { status: 204 }); }
  if (url.startsWith("https://api.anthropic.com/")) { anthropic.push(JSON.parse(init.body)); return new Response(sse(rounds.shift() || [start, ...txt(0, "OK."), ...end("end_turn")]), { status: 200 }); }
  const h = new Headers(init.headers || {});
  if (url.startsWith("/")) { h.set("Origin", BASE); url = BASE + url; }
  if (init.body !== undefined) h.set("Content-Length", String(Buffer.byteLength(init.body)));
  h.set("CF-Connecting-IP", "198.51.100.9");
  return worker.fetch(new Request(url, { method: init.method || "GET", headers: h, body: init.body }), env, ctx);
};
const runner = (path, body) => worker.fetch(new Request(BASE + path, { method: body ? "POST" : "GET",
  headers: { Authorization: "Bearer up", "Content-Type": "application/json", ...(body ? { "Content-Length": String(Buffer.byteLength(JSON.stringify(body))) } : {}) },
  body: body ? JSON.stringify(body) : undefined }), env, ctx).then((r) => r.json());

let ls = new Map();
function page() {
  globalThis.document = makeDocument();
  globalThis.localStorage = { getItem: (k) => ls.get(k) ?? null, setItem: (k, v) => ls.set(k, String(v)) };
  globalThis.matchMedia = () => ({ matches: false });
  globalThis.requestAnimationFrame = (f) => setTimeout(f, 0);
  globalThis.cancelAnimationFrame = (t) => clearTimeout(t);
  globalThis.DOMParser = class { parseFromString() { throw new Error("no charts here"); } };
  const html = readFileSync(new URL("public/index.html", W), "utf8");
  for (const m of html.matchAll(/<(\w+)[^>]*\bid="([\w-]+)"([^>]*)>/g)) {
    const n = document.getElementById(m[2]);
    n.hidden = /\shidden[\s>]/.test(m[0]);
  }
  return document;
}
const until = async (f, what, ms = 8000) => { const t = Date.now(); while (!(await f())) { if (Date.now() - t > ms) throw new Error("timed out: " + what); await new Promise((r) => setTimeout(r, 20)); } };
const seenUntil = async (f, what) => until(() => { if (f()) return true; document.dispatch("visibilitychange"); return false; }, what);
const $ = (id) => document.getElementById(id);
const cards = () => $("msgs").querySelectorAll("div.gmcard");
const btn = (root, label) => root.querySelectorAll("button").find((b) => b.textContent === label) || null;
const ok = (msg) => console.log("ok  " + msg);

// the league's calendar around today (expiry reads it), and the deadline
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (day, n) => { const d = new Date(`${day}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const TODAY = pacificDay(Date.now());
let mon = TODAY; while (new Date(`${mon}T12:00:00Z`).getUTCDay() !== 1) mon = addDays(mon, -1);
const WEEKS = Object.fromEntries([0, 1, 2, 3].map((i) => [String(8 + i), [addDays(mon, 7 * i), addDays(mon, 7 * i + 6)]]));
const snap = (builtAt) => ({ schema: 1, built_at: builtAt, run: { id: "r", label: "the 6:04 AM run" }, league: { week: 8,
  move: { kind: "chat", effective: addDays(mon, 7), budget_week: 8 }, weeks: WEEKS, trade_deadline: addDays(TODAY, 80) },
  teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } });
const putSnap = (s) => worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "9999" },
  body: JSON.stringify(s) }), env, ctx);

const TRADE = "Marcus trade Dana: gives Leo Vance, 2027 1st; gets 2027 1st (Dana)";
const row = (a, b) => ({ k: "title", label: "Title odds", cells: [{ v: a, d: "−1.2%", dir: "down", noise: "" }, { v: b, d: "+1.7%", dir: "up", noise: "" }] });
const CARD = { head: "Trade priced", from: "from Mon 12-14", cols: ["Marcus", "Dana"], sides: ["Marcus gets Dana's 2027 1st", "Dana gets Marcus's 2027 1st + Leo Vance"],
  drops: [], rows: [row("31.0% → 29.8%", "18.4% → 20.1%")], picks: [], foot: ["Priced on the 12:07 AM nightly run · 20,000 sims"] };
const CARD_P = { ...CARD, cols: ["Dana", "Marcus"], sides: [...CARD.sides].reverse(), rows: [{ ...row("x", "y"), cells: [...row("31.0% → 29.8%", "18.4% → 20.1%").cells].reverse() }] };

async function signUp(manager, code) {
  ls.delete("gm-chat-seen");                                  // a different phone: the setup view first
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, 'now', ?)")
    .run(await sha256(normInvite(code)), manager, Math.floor(Date.now() / 1000) + 3600);
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = code; $("p1").value = $("p2").value = `correct horse battery staple ${manager}`;
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden && !$("pleft").hidden, `${manager}'s chat view`, 20000);
}

test("trade offers on the real page and Worker: Send, the offer from her side, Re-price (free), Counter, Accept", { timeout: 120000 }, async () => {
try {
await putSnap(snap(new Date(Date.now() - 3600e3).toISOString()));

// ---------------------------------------------------------------- Marcus: price, then Send
page();
await import(new URL("public/app.js?t2a", W));
await signUp("Marcus", "MARC-M9XA-3PD8");
rounds = [[start, ...txt(0, "That needs both teams' numbers."), ...tool(1, "t1", "propose_trade", { trade: TRADE, why: "1st + Vance for Dana's 1st" }), ...end("tool_use")],
  [start, ...txt(0, "Tap Price it."), ...end("end_turn")]];
$("ta").value = "My 1st and Vance for Dana's 1st?"; $("comp").dispatch("submit");
await until(() => cards().length === 1 && btn(cards()[0], "Price it"), "the confirm card");
btn(cards()[0], "Price it").click();
await until(() => github.length === 1, "the pricing's dispatch");
const pj = github[0].inputs.job;
await runner(`/price_job/${pj}`);
await runner("/price_result", { job: pj, verdict: "answered", summary: "Trade priced ...",
  result: { kind: "trade", card: CARD, card_partner: CARD_P, summary_partner: "Dana's side ..." }, run: "the 12:07 AM nightly run" });
rounds = [[start, ...txt(0, "You give up 1.2 points."), ...end("end_turn")]];
await seenUntil(() => env.DB.raw.prepare("SELECT delivered FROM price_jobs WHERE id = ?").get(pj).delivered, "delivery");
let res = cards()[1];
await until(() => btn(res, "Send to Dana"), "Send to Dana under the result card");
assert.match(res.textContent, /Only Dana sees it, priced from his side; it's free for him\./);
assert.equal(env.DB.raw.prepare("SELECT moves FROM price_jobs WHERE id = ?").get(pj).moves, TRADE, "kept for Send");
ok("Marcus's trade result card: Send to Dana");
btn(res, "Send to Dana").click();
await until(() => env.DB.raw.prepare("SELECT COUNT(*) n FROM offers").get().n === 1 && /Sent to Dana · open until /.test(cards()[1].textContent), "Sent");
assert.ok(btn(cards()[1], "Withdraw")); assert.equal(btn(cards()[1], "Send to Dana"), null);
assert.equal(github.length, 1, "sending dispatches nothing");
await until(() => !$("offers").hidden && /Trade offers · 1 sent/.test($("offers").textContent), "the line at the top");
const oid = env.DB.raw.prepare("SELECT id FROM offers").get().id;
ok("Send: the offer from his job; the card reads Sent to Dana with Withdraw; the line at the top: 1 sent");
$("mOut").dispatch("click");                                  // signs out: his page's timers stop
await until(() => !$("v-signin").hidden, "signed out");

// ---------------------------------------------------------------- Tyler: nothing
page();
await import(new URL("public/app.js?t2t", W));
await signUp("Tyler", "TYLE-M9XA-3PD8");
await new Promise((r) => setTimeout(r, 200));
assert.ok($("offers").hidden); assert.equal(cards().length, 0);
assert.ok(!document.body.textContent.includes("Leo Vance"));
ok("Tyler's page: no line, no card, no trace");
$("mOut").dispatch("click");
await until(() => !$("v-signin").hidden, "Tyler signed out");

// ---------------------------------------------------------------- Dana: the offer, from her side
page();
await import(new URL("public/app.js?t2b", W));
await signUp("Dana", "DANA-M9XA-3PD8");
await until(() => !$("offers").hidden && /Trade offers · 1 from Marcus/.test($("offers").textContent), "Dana's line at the top");
await until(() => $("msgs").querySelectorAll("div.ocard").length === 1, "the offer's card in her chat");
let oc = () => $("msgs").querySelectorAll("div.ocard")[0];
assert.match(oc().textContent, /^Trade offer from Marcus/);
assert.deepEqual(oc().querySelectorAll("th").map((x) => x.textContent), ["", "Dana", "Marcus"]);
assert.match(oc().textContent, /Title odds18\.4% → 20\.1% \+1\.7%31\.0% → 29\.8% −1\.2%/);
assert.deepEqual(oc().querySelectorAll("button").map((b) => b.textContent), ["Decline", "Counter", "Accept"]);
assert.match(oc().textContent, /Priced by Marcus at .*, shown from your side/);
await until(() => env.DB.raw.prepare("SELECT chat_seen FROM offers WHERE id = ?").get(oid).chat_seen, "offer_seen");
assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE manager = 'Dana'").get().n, 1, "the card, stored once (sealed)");
assert.ok(!env.DB.raw.prepare("SELECT ct FROM messages WHERE manager = 'Dana'").get().ct.includes("Leo"));
assert.equal($("pleftT").textContent, "Pricings left today: 3 of 3");
ok("Dana: Trade offers · 1 from Marcus; the card in her chat from her side (Dana | Marcus), Decline / Counter / Accept; stored sealed");

// -- Counter: her GM helps
btn(oc(), "Counter").click();
assert.equal($("ta").value, "Help me counter Marcus's offer.");
$("ta").value = "";
ok("Counter: the composer asks her GM");

// -- a newer run: Re-price (free)
await putSnap(snap(new Date().toISOString()));
await seenUntil(() => btn(oc(), "Re-price (free)"), "Re-price after a newer run");
assert.match(oc().textContent, /A newer run came since it was priced\./);
btn(oc(), "Re-price (free)").click();
await until(() => github.length === 2 && cards().some((c) => /^Pricing the trade…/.test(c.textContent)), "the re-price's pending card");
assert.deepEqual(Object.keys(github[1].inputs), ["job"]);
const rj = github[1].inputs.job;
assert.equal(env.DB.raw.prepare("SELECT counted FROM price_jobs WHERE id = ?").get(rj).counted, 0);
const rjob = await runner(`/price_job/${rj}`);
assert.equal(rjob.manager, "Dana"); assert.equal(rjob.kind, "trade");
await new Promise((r) => setTimeout(r, 15));
await runner("/price_result", { job: rj, verdict: "answered", summary: "Re-priced ...", result: { kind: "trade", card: { ...CARD_P, from: "from Mon 12-21",
  rows: [{ k: "title", label: "Title odds", cells: [{ v: "17.0% → 22.2%", d: "+5.2%", dir: "up", noise: "" }, { v: "33.3% → 30.0%", d: "−3.3%", dir: "down", noise: "" }] }] } },
  run: "the 9:00 AM run" });
rounds = [[start, ...txt(0, "From your side it still helps you."), ...end("end_turn")]];
await seenUntil(() => env.DB.raw.prepare("SELECT delivered FROM price_jobs WHERE id = ?").get(rj).delivered, "the re-price delivered");
const rc = cards().find((c) => c.querySelector("div.tres"));
assert.match(rc.textContent, /Re-priced from your side · it didn't use one of your pricings/);
assert.equal(rc.querySelectorAll("button").length, 0, "no Send on a re-price");
assert.equal($("pleftT").textContent, "Pricings left today: 3 of 3");
await seenUntil(() => /Re-priced from your side at /.test(oc().textContent) && /17\.0% → 22\.2% \+5\.2%/.test(oc().textContent), "the offer's card shows her re-price");
assert.equal(btn(oc(), "Re-price (free)"), null);
ok("Re-price (free): a pricing in her chat with the GM's read, no Send on it, her counter still 3 of 3; the offer shows it");

// -- Accept: the check, then Accepted
btn(oc(), "Accept").click();
await until(() => /^Accepting/.test(oc().textContent) && github.length === 3, "Accepting");
const cj = github[2].inputs.job;
const cjob = await runner(`/price_job/${cj}`);
assert.equal(cjob.kind, "trade_check"); assert.equal(cjob.manager, "Dana");
assert.ok(!cards().some((c) => /Pricing the trade/.test(c.textContent) && cards().indexOf(c) > cards().indexOf(rc)), "never a pricing card");
await runner("/price_result", { job: cj, verdict: "answered", summary: "The trade still passes every rule.", result: { kind: "trade_check", ok: true } });
await seenUntil(() => /^Accepted \d\d-\d\d/.test(oc().textContent), "Accepted");
assert.match(oc().textContent, /Do it on Yahoo and post it in the group chat; it takes effect the Monday after \(rule 13\)\./);
assert.equal(oc().querySelectorAll("button").length, 0);
assert.equal($("pleftT").textContent, "Pricings left today: 3 of 3");
ok("Accept: Accepting (the re-check, never a pricing card), then Accepted: do it on Yahoo");

// -- her GM reads the card as text
rounds = [[start, ...txt(0, "Done."), ...end("end_turn")]];
$("ta").value = "What did I just do?"; $("comp").dispatch("submit");
await until(() => anthropic.length && /What did I just do\?/.test(JSON.stringify(anthropic.at(-1).messages)), "her question");
// her GM knows the offer from its block (his own offers, and the league's agreed trades); the offer card itself opens
// this chat, and the history the model gets starts at his first question (cleanTurns: the API wants a user turn first)
assert.match(anthropic.at(-1).system[2].text, /Received from Marcus \(accepted on [^)]*\): Marcus trade Dana/);
assert.match(anthropic.at(-1).system[2].text, /Agreed trades[\s\S]*Marcus and Dana agreed on/);
assert.ok(!JSON.stringify(anthropic.at(-1).messages).includes("gm-card"));
ok("her GM knows it from its block; no card JSON ever reaches the model");
} finally {
  $("mOut")?.dispatch("click");                               // signs out: the page's polls stop, so the run ends
}
});
