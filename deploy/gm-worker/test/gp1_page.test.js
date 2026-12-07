// GP1's click-through, without a browser: the real chat page (public/app.js) on a tiny fake DOM
// (test/fake_dom.js), against the real Worker (src/index.js) with node:sqlite as D1, a Map as KV, and
// fake GitHub and Anthropic. Made-up league. The flow the mock shows: the GM proposes, the confirm card,
// Price it, the pending card, he keeps chatting, the result card and the GM's read on coming back, what's
// stored (ciphertext; it opens to the cards), a reload, Not now, a refusal, a timeout, the cap.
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

test("the pricing flow on the real page and Worker", { timeout: 120000 }, async () => {
// -- setup: an invite, the snapshot
env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
  .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
await worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "999" },
  body: JSON.stringify({ schema: 1, built_at: "x", run: { id: "r", label: "the 6:04 AM run" }, league: { week: 7,
    move: { kind: "monday", effective: "2026-12-14", budget_week: 8 }, weeks: { "9": ["2026-12-21", "2026-12-27"] } }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } }) }), env, ctx);

page();
let app = await import(new URL("public/app.js?1", W));
await until(() => !$("v-setup").hidden, "the setup view");
$("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
$("setupForm").dispatch("submit");
await until(() => !$("v-chat").hidden, "the chat view", 20000);
await until(() => !$("pleft").hidden, "the counter");
assert.equal($("pleftT").textContent, "Pricings left today: 3 of 3");
assert.equal($("pdots").children.filter((u) => !u.classList.contains("used")).length, 3);
ok("signed up; the counter reads 3 of 3 with three dots");

// -- a question: the GM proposes
rounds = [[start, ...txt(0, "Okoro isn't in your Advice."), ...tool(1, "p1", "propose_price", { moves: "Marcus: +Jalen Okoro -Marcus Vance", why: "not in Advice" }), ...end("tool_use")],
  [start, ...txt(0, "Tap Price it for the engine's number: about a minute, 1 of your 3."), ...end("end_turn")]];
$("ta").value = "What if I picked up Jalen Okoro for Marcus Vance?";
$("comp").dispatch("submit");
await until(() => cards().length === 1 && env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 3, "the confirm card, stored");
let c = cards()[0];
assert.match(c.textContent, /Price this move\?\+ Jalen Okoro − Marcus Vance Mon 12-14 window · week 8 add/);
const btns = c.querySelectorAll("button");
assert.deepEqual(btns.map((b) => b.textContent), ["Not now", "Price it"]);
assert.match(c.textContent, /Uses 1 of your 3 today · about a minute/);
assert.equal(c.querySelector("span.add").textContent, "+ Jalen Okoro");
assert.equal(c.querySelector("span.drop").textContent, "− Marcus Vance");
assert.equal(github.length, 0);
ok("the GM's answer, then the confirm card (+ green, − red, the window), stored as 3 turns; nothing dispatched");

// -- Price it
btns[1].click();
await until(() => cards().length === 2, "the pending card");
assert.equal(github.length, 1); assert.deepEqual(Object.keys(github[0].inputs), ["job"]);
assert.match(cards()[1].textContent, /Pricing \+ Jalen Okoro − Marcus Vance …About a minute\. You can keep chatting; the numbers land here\./);
assert.match(cards()[0].textContent, /Pricing…/);
assert.equal(cards()[0].querySelectorAll("button").length, 0);
assert.equal($("pleftT").textContent, "Pricings left today: 2 of 3");
assert.equal($("pdots").children.filter((u) => u.classList.contains("used")).length, 1);
ok("Price it: dispatched with the job id only; the pending card; the confirm card says Pricing…; 2 of 3");

// -- he keeps chatting while it runs
rounds = [[start, ...txt(0, "Vance has 2 games in week 8."), ...end("end_turn")]];
$("ta").value = "How many games does Vance have?"; $("comp").dispatch("submit");
await until(() => env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 5, "a question while pricing");
ok("kept chatting while it priced");

// -- the runner: fetch, price (a real gm_price.public JSON when there is one), post
const id = github[0].inputs.job;
const j = await runner(`/price_job/${id}`);
assert.equal(j.manager, "Marcus"); assert.equal(j.moves, "Marcus: +Jalen Okoro -Marcus Vance");
const real = null;                  // made-up numbers here (the builder also ran it on a real gm_price.public JSON)
const result = real ? real.res.result : { horizon: { kind: "monday", first_week: 8 }, steps: [{ kind: "monday", move: { add: "Jalen Okoro", drop: "Marcus Vance" }, budget_week: 8, adds_left_before: 3, adds_left_after: 2, drop_keep: 0.04, also_wanted_by: [["Tyler", ["Balanced"]]] }],
  total: { weeks: [{ week: 8, opponent: "Tyler", wp_before: 0.541, wp_after: 0.589, dwp: 0.048, dpts: 31.5 }], odds: { title: 0.011 }, noise: { within: false } } };
assert.equal((await runner("/price_result", { job: id, verdict: "answered", summary: "**Price:** `Marcus: +Jalen Okoro -Marcus Vance` ... Wk 8 +4.8%", result, run: "the 6:03 AM nightly run" })).stored, "done");

// -- he comes back to the page: the poll delivers it, the GM reads it
rounds = [[start, ...txt(0, "It's a real gain: almost 5 points of week-8 win chance."), ...end("end_turn")]];
const msgsBefore = env.DB.raw.prepare("SELECT messages FROM usage").get().messages;
document.dispatch("visibilitychange");
await until(() => env.DB.raw.prepare("SELECT delivered FROM price_jobs WHERE id = ?").get(id).delivered, "delivery and the ack");
c = cards();
assert.equal(c.length, 2, "the pending card became the result card");
const res = c[1];
assert.ok(res.querySelector("div.pres"), "a result card");
assert.ok(res.querySelectorAll("tr").length >= 3);
assert.match(res.textContent, /^Engine price · /);
assert.match(cards()[0].textContent, /Priced below\./);
const read = $("msgs").children.at(-1);
assert.ok(read.classList.contains("him") && /real gain/.test(read.innerHTML), "the GM's read under the card");
assert.match(anthropic.at(-1).messages.at(-1).content, /Automatic message/);
assert.equal(env.DB.raw.prepare("SELECT messages FROM usage").get().messages, msgsBefore, "the read isn't one of the 40");
const row = env.DB.raw.prepare("SELECT * FROM price_jobs WHERE id = ?").get(id);
assert.equal(row.moves, null); assert.equal(row.result, null);
assert.equal($("pleftT").textContent, "Pricings left today: 2 of 3");
ok(`the result card (${res.querySelectorAll("tr").length} rows${real ? ", from a real gm_price.public JSON" : ""}) and the GM's read; acked: the plain text is gone; the read not counted`);

// -- what's stored: ciphertext only; it opens to the card and the read
const acct = env.DB.raw.prepare("SELECT salt FROM accounts").get();
const { key } = await deriveKeys("correct horse battery staple", acct.salt);
const stored = env.DB.raw.prepare("SELECT role, iv, ct FROM messages ORDER BY id").all();
assert.equal(stored.length, 7);
assert.ok(stored.every((t) => !/Okoro|real gain/.test(t.ct)));
const opened = [];
for (const t of stored) opened.push(await openCt(key, t.iv, t.ct, aadFor("Marcus", t.role)));
assert.deepEqual(opened.map((t) => parseCard(t)?.kind || null), [null, null, "propose", null, null, "result", null]);
assert.match(opened[6], /real gain/);
ok("stored encrypted: question, answer, proposal card, question, answer, result card, the read");

// -- a reload (a new page on the same phone: no saved session in this fake, so sign in)
page();
ls.set("gm-chat-seen", "1");
app = await import(new URL("public/app.js?2", W));
await until(() => !$("v-signin").hidden, "the sign-in view");
$("who").children.find((b) => b.textContent === "Marcus").click();
$("sp").value = "correct horse battery staple";
$("signForm").dispatch("submit");
await until(() => !$("v-chat").hidden && cards().length === 2, "the chat with its cards", 20000);
assert.match(cards()[0].textContent, /Priced below\./);
assert.ok(cards()[1].querySelector("div.pres"));
assert.equal($("pleftT").textContent, "Pricings left today: 2 of 3");
ok("reload: the cards redraw from the stored turns (the proposal says Priced below.)");

// -- the next question sends cards to the GM as text, never JSON
rounds = [[start, ...txt(0, "Sure."), ...end("end_turn")]];
$("ta").value = "Thanks"; $("comp").dispatch("submit");
await until(() => env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 9, "a question after");
const sent = JSON.stringify(anthropic.at(-1).messages);
assert.ok(sent.includes("[Engine price of Marcus: +Jalen Okoro -Marcus Vance") && sent.includes("[Proposed a pricing:"));
assert.ok(!sent.includes("gm-card") && !sent.includes("\\u0001"));
ok("cards go to the GM as plain text ([Engine price …]), never as their JSON");

// -- a second proposal: Not now; a third: a refusal; a fourth: no result in 5 minutes
rounds = [[start, ...tool(0, "p2", "propose_price", { moves: "+Sam Free -Theo Banks", why: "x" }), ...end("tool_use")], [start, ...txt(0, "Want it priced?"), ...end("end_turn")]];
$("ta").value = "And Sam Free for Theo Banks?"; $("comp").dispatch("submit");
await until(() => cards().length === 3, "a second proposal");
// GM4 (12-07): Not now is ignored while the answer is still being stored (busy), and the card shows before
// that ends: a single click raced it. Tap until it takes, as a person would.
await until(() => { cards()[2].querySelectorAll("button")[0]?.click(); return /Not priced\./.test(cards()[2].textContent); }, "Not now");
await until(() => env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 13, "the declined card stored");
assert.equal(github.length, 1);
ok("Not now: no pricing, the card says Not priced. (stored)");

rounds = [[start, ...tool(0, "p3", "propose_price", { moves: "+Sam Free -Theo Banks claim", why: "x" }), ...end("tool_use")], [start, ...txt(0, "Tap to price."), ...end("end_turn")]];
$("ta").value = "As a claim then?"; $("comp").dispatch("submit");
await until(() => cards().length === 4 && cards()[3].querySelectorAll("button").length === 2, "a third proposal");
assert.match(cards()[3].textContent, /Chat claim · joins/);
cards()[3].querySelectorAll("button")[1].click();
await until(() => github.length === 2 && cards().length === 5, "pricing 2");
const id2 = github[1].inputs.job;
await runner(`/price_job/${id2}`);
await runner("/price_result", { job: id2, verdict: "refused", summary: (real ? real.res2.summary : "Marcus has no adds left in week 8.") + "\n\nAccepted forms:\n- `x`" });
rounds = [[start, ...txt(0, "No adds left this week, so the engine won't price a claim."), ...end("end_turn")]];
document.dispatch("visibilitychange");
await until(() => env.DB.raw.prepare("SELECT delivered FROM price_jobs WHERE id = ?").get(id2).delivered, "the refusal delivered");
assert.match(cards()[4].textContent, /^Not priced/); assert.match(cards()[4].textContent, /It didn't use one of your 3\./);
assert.ok(!/Accepted forms/.test(cards()[4].textContent));
assert.equal($("pleftT").textContent, "Pricings left today: 2 of 3");
ok("a refusal: the engine's words on the card, the GM explains, the pricing given back (2 of 3)");

rounds = [[start, ...tool(0, "p4", "propose_price", { moves: "+Big Center -Theo Banks", why: "x" }), ...end("tool_use")], [start, ...txt(0, "Tap."), ...end("end_turn")]];
$("ta").value = "Big Center?"; $("comp").dispatch("submit");
await until(() => cards().length === 6 && cards()[5].querySelectorAll("button").length === 2, "a fourth proposal");
cards()[5].querySelectorAll("button")[1].click();
await until(() => github.length === 3 && $("pleftT").textContent.includes("1 of 3"), "pricing 3");
env.DB.raw.prepare("UPDATE price_jobs SET created = created - 400 WHERE id = ?").run(github[2].inputs.job);
const calls = anthropic.length;
document.dispatch("visibilitychange");
await until(() => /didn't come back/.test(cards().at(-1).textContent), "the timeout card");
assert.equal($("pleftT").textContent, "Pricings left today: 2 of 3");
await until(() => env.DB.raw.prepare("SELECT delivered FROM price_jobs WHERE id = ?").get(github[2].inputs.job).delivered, "acked");
assert.equal(anthropic.length, calls, "no GM read for a failure");
ok("no result in 5 minutes: \"The pricing didn't come back. It didn't use one of your 3.\" (given back)");

// -- the cap: three counted today -> the card says none left, and the GM is told
env.DB.raw.prepare("UPDATE usage SET pricings = 3").run();
rounds = [[start, ...tool(0, "p5", "propose_price", { moves: "+Sam Free -Theo Banks", why: "x" }), ...end("tool_use")], [start, ...txt(0, "You're out of pricings today."), ...end("end_turn")]];
$("ta").value = "One more?"; $("comp").dispatch("submit");
await until(() => /out of pricings/.test($("msgs").children.at(-1).innerHTML), "the answer at the cap");
assert.equal(cards().length, 7, "no card at 0 left");
assert.match(anthropic.at(-1).messages.at(-1).content[0].content, /used today's 3 pricings/);
ok("at 0 left: no confirm card; the GM is told and says so");
});
