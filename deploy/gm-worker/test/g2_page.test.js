// G2's click-through, without a browser (gp1_page.test.js's harness): the real chat page (public/app.js) on the
// fake DOM against the real Worker, fake GitHub and Anthropic, a made-up league. The GM proposes a trade, the
// confirm card ("Price this trade?", the two sides, "about a few minutes"), Price it (/price with kind "trade",
// the job id only to GitHub), the pending card, the runner (the job's kind), the result card (the engine's
// strings: the table, the picks' bars, the footer, "1 of 3 today"), the GM's read, the stored card as text.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { makeDocument } from "./fake_dom.js";

const W = new URL("../", import.meta.url);
const worker = (await import(new URL("src/index.js", W))).default;
const { sha256, normInvite } = await import(new URL("src/index.js", W));
const { deriveKeys, open: openCt, aadFor } = await import(new URL("public/client_crypto.js", W));
const { parseCard } = await import(new URL("public/pricing.js", W));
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
  ANTHROPIC_API_KEY: "k", UPLOAD_TOKEN: "up", GITHUB_DISPATCH_TOKEN: "gh", HUB_URL: "https://nickrolen.github.io/newsletter-hub/" };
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
  if (url.startsWith("https://api.anthropic.com/")) { anthropic.push(JSON.parse(init.body)); return new Response(sse(rounds.shift() || []), { status: 200 }); }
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
  // the page's elements that start hidden (index.html)
  const html = readFileSync(new URL("public/index.html", W), "utf8");
  for (const m of html.matchAll(/<(\w+)[^>]*\bid="([\w-]+)"([^>]*)>/g)) {
    const tagAttrs = m[0];
    const n = document.getElementById(m[2]);
    n.hidden = /\shidden[\s>]/.test(tagAttrs);
  }
  return document;
}
const until = async (f, what, ms = 8000) => { const t = Date.now(); while (!(await f())) { if (Date.now() - t > ms) throw new Error("timed out: " + what); await new Promise((r) => setTimeout(r, 20)); } };
const $ = (id) => document.getElementById(id);
const cards = () => $("msgs").querySelectorAll("div.gmcard");
const ok = (msg) => console.log("ok  " + msg);

const TRADE = "Marcus trade Dana: gives Leo Vance, 2027 1st; gets 2027 1st (Dana)";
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
    bars: [{ k: "Pick 1", p: "22%", w: "57.9%", h: "1.01: Ann Ray 44.1 (24-25) · 1 draft: rough" },
      { k: "Pick 2", p: "38%", w: "100.0%", h: "1.02: …" }, { k: "Pick 3", p: "26%", w: "68.4%", h: "1.03: …" },
      { k: "Pick 4", p: "14%", w: "36.8%", h: "1.04: <b>not html</b>" }] }],
  foot: ["Priced on the 12:07 AM nightly run on Tue 12-08 · 20,000 sims", "Picks aren't in the odds above."] };

test("the trade pricing flow on the real page and Worker", { timeout: 120000 }, async () => {
env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
  .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
await worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "999" },
  body: JSON.stringify({ schema: 1, built_at: "x", run: { id: "r", label: "the 6:04 AM run" }, league: { week: 7,
    move: { kind: "chat", effective: "2026-12-14", budget_week: 7 }, weeks: {} }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } }) }), env, ctx);
page();
await import(new URL("public/app.js?g2a", W));
await until(() => !$("v-setup").hidden, "the setup view");
$("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
$("setupForm").dispatch("submit");
await until(() => !$("v-chat").hidden && !$("pleft").hidden, "the chat view", 20000);

// -- the GM proposes a trade
rounds = [[start, ...txt(0, "That needs both teams' numbers."), ...tool(1, "t1", "propose_trade", { trade: TRADE, why: "1st + Vance for Dana's 1st" }), ...end("tool_use")],
  [start, ...txt(0, "Tap Price it: a few minutes, 1 of your 3."), ...end("end_turn")]];
$("ta").value = "My 1st and Vance for Dana's 1st?"; $("comp").dispatch("submit");
await until(() => cards().length === 1 && env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 3, "the confirm card, stored");
let c = cards()[0];
assert.match(c.textContent, /^Price this trade\?Marcus gets 2027 1st \(Dana\)Dana gets Leo Vance, 2027 1st/);
assert.match(c.textContent, /Uses 1 of your 3 today · about a few minutes/);
assert.deepEqual(c.querySelectorAll("button").map((b) => b.textContent), ["Not now", "Price it"]);
ok("the confirm card: Price this trade?, the two sides, about a few minutes");

// -- Price it: kind trade, the job id only
c.querySelectorAll("button")[1].click();
await until(() => cards().length === 2, "the pending card");
assert.equal(github.length, 1); assert.deepEqual(Object.keys(github[0].inputs), ["job"]);
assert.match(cards()[1].textContent, /^Pricing the trade…A few minutes\./);
assert.equal($("pleftT").textContent, "Pricings left today: 2 of 3");
const id = github[0].inputs.job;
const j = await runner(`/price_job/${id}`);
assert.deepEqual(j, { id, manager: "Marcus", moves: TRADE, kind: "trade" });
ok("Price it: /price kind trade; the job id only to GitHub; the pending card; the runner sees kind trade");

// -- the result
await runner("/price_result", { job: id, verdict: "answered", summary: "Trade priced, from Mon 12-14: ...\nPicks aren't in the odds above.",
  result: { kind: "trade", card: CARD_JSON }, run: "the 12:07 AM nightly run on Tue 12-08" });
rounds = [[start, ...txt(0, "You give up 1.2 points of title odds for a pick that lands 2nd most often."), ...end("end_turn")]];
document.dispatch("visibilitychange");
await until(() => env.DB.raw.prepare("SELECT delivered FROM price_jobs WHERE id = ?").get(id).delivered, "delivery and the ack");
c = cards();
assert.equal(c.length, 2);
const res = c[1];
assert.ok(res.querySelector("div.tres"), "the trade card");
assert.deepEqual(res.querySelectorAll("th").map((x) => x.textContent), ["", "Marcus", "Dana"]);
assert.equal(res.querySelectorAll("tr").length, 5);
assert.match(res.textContent, /^Trade priced/);
assert.match(res.textContent, /Title odds31\.0% → 29\.8% −1\.2%18\.4% → 20\.1% \+1\.7%/);
assert.match(res.textContent, /vs Tyler/); assert.match(res.textContent, /Keep chance: Leo Vance41%/);
assert.equal(res.querySelectorAll("div.tbar").length, 4);
assert.match(res.textContent, /Pick 122%1\.01: Ann Ray 44\.1 \(24-25\) · 1 draft: rough/);
assert.ok(res.textContent.includes("<b>not html</b>"), "the engine's strings are text, never HTML");
assert.match(res.textContent, /Picks aren't in the odds above\.Pricing 1 of 3 on (?:Sun|Mon|Tue|Wed|Thu|Fri|Sat) \d\d-\d\d$/);
assert.match(cards()[0].textContent, /Priced below\./);
assert.match(anthropic.at(-1).messages.at(-1).content, /Trade: Marcus trade Dana/);
ok("the result card: the table (Marcus | Dana), the picks' bars with their history, the footer; the GM's read");

// -- the stored card goes back to the GM as text
rounds = [[start, ...txt(0, "Sure."), ...end("end_turn")]];
$("ta").value = "Thanks"; $("comp").dispatch("submit");
await until(() => env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 7, "a question after");
const sent = JSON.stringify(anthropic.at(-1).messages);
assert.ok(sent.includes("[Engine price of the trade Marcus trade Dana") && sent.includes("[Proposed a trade pricing:"));
assert.ok(!sent.includes("gm-card"));
ok("cards go to the GM as plain text, never JSON");
});
