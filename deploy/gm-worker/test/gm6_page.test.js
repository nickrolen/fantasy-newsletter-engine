// GM6's click-through, without a browser (t2_page.test.js's harness): the real chat page on the fake DOM against the real
// Worker. Marcus has a plan that stopped working: the card at the top in plain words, Price puts a confirm card in his chat
// (no pricing used until Price it), a second tap adds none, "Ask me about it" fills the box; Dana's page shows none of it;
// the card goes when the next run has none. Dana has an offer: the chip "1 offer waiting" opens it.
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


const PLAN = { entry: 7, text: "Marcus move: IL+Zed Sentinelle IL-Leo Vance", day: "Mon 12-28", head: "Your plan for Mon 12-28 no longer works",
  why: "Zed Sentinelle is healthy, so he can't go into an IL slot.", alternatives: [{ label: "Activate Leo Vance, drop Zed Sentinelle",
    entry: "Marcus move: IL-Leo Vance -Zed Sentinelle", price: "Marcus: IL-Leo Vance -Zed Sentinelle; without entry 7", when: "Mon 12-28 window" }] };
const putSnap = (rows) => worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "9999" },
  body: JSON.stringify({ schema: 1, built_at: new Date().toISOString(), run: { id: "r", label: "the 6:04 AM run" }, league: { week: 9 },
    teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} }, ledger_recheck: { as_of: "2026-12-22T00:10:00-08:00", by_manager: { Marcus: rows } } }) }), env, ctx);

async function signUp(manager, code) {
  ls.delete("gm-chat-seen");                                  // a different phone: the setup view first
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, 'now', ?)")
    .run(await sha256(normInvite(code)), manager, Math.floor(Date.now() / 1000) + 3600);
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = code; $("p1").value = $("p2").value = `correct horse battery staple ${manager}`;
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden && !$("pleft").hidden, `${manager}'s chat view`, 20000);
}


test("a broken plan's card and the offers chip on the real page and Worker", { timeout: 60000 }, async () => {
try {
await putSnap([PLAN]);
page();
await import(new URL("public/app.js?gm6a", W));
await signUp("Marcus", "MARC-M9XA-3PD8");
await until(() => !$("plans").hidden, "the plan's card");
assert.match($("plans").textContent, /^Your plan for Mon 12-28 no longer works: Zed Sentinelle is healthy, so he can't go into an IL slot\./);
assert.deepEqual($("plans").querySelectorAll("button").map((b) => b.textContent), ["Price: Activate Leo Vance, drop Zed Sentinelle", "Ask me about it"]);
assert.ok($("ochip").hidden);
const price = $("plans").querySelectorAll("button")[0];
price.click();
await until(() => cards().length === 1 && env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 1, "the confirm card, stored");
assert.match(cards()[0].textContent, /^Price this move\?.*in place of your old plan.*Mon 12-28 window/);
assert.ok(!cards()[0].textContent.includes("entry 7"));
assert.equal(github.length, 0, "no pricing until Price it");
assert.equal($("pleftT").textContent, "Pricings left today: 3 of 3");
$("plans").querySelectorAll("button")[0].click();
await new Promise((r) => setTimeout(r, 80));
assert.equal(cards().length, 1, "a second tap adds no second card");
btn(cards()[0], "Price it").click();
await until(() => github.length === 1, "the pricing's dispatch");
const job = await runner(`/price_job/${github[0].inputs.job}`);
assert.equal(job.moves, PLAN.alternatives[0].price); assert.equal(job.manager, "Marcus");
btn($("plans"), "Ask me about it").click();
assert.equal($("ta").value, "My plan for Mon 12-28 doesn't work any more. What should I do?");
$("ta").value = "";
await putSnap([]);                                          // the next run: it holds, or was voided
await seenUntil(() => $("plans").hidden && !$("plans").textContent, "the card goes");
await putSnap([PLAN]);
await seenUntil(() => !$("plans").hidden, "and back");
$("mOut").dispatch("click");
await until(() => !$("v-signin").hidden, "signed out");
assert.equal($("plans").textContent, "", "nothing stays for the next one on this phone");

env.DB.raw.prepare("INSERT INTO offers (id, sender, receiver, pair, trade, job, state, created, until, expires, priced, chat_seen) VALUES (?, 'Marcus', 'Dana', 'Dana|Marcus', ?, 'j', 'open', ?, '2099-01-05', 4070908800, '{}', 'x')")
  .run("OOOOOOOOOOOOOOOOOOOOOO", "Marcus trade Dana: gives Leo Vance; gets Kai Brandt", Math.floor(Date.now() / 1000));
page();
await import(new URL("public/app.js?gm6b", W));
await signUp("Dana", "DANA-M9XA-3PD8");
await until(() => !$("ochip").hidden, "the chip");
assert.equal($("ochip").textContent, "1 offer waiting");
assert.ok($("plans").hidden && !document.body.textContent.includes("Sentinelle"));
assert.ok(!$("offers").querySelector("details").open);
$("ochip").dispatch("click");
assert.ok($("offers").querySelector("details").open, "a tap opens his offers");
btn($("offers"), "Decline").click();
await until(() => $("ochip").hidden, "answered: the chip goes");
} finally { $("mOut")?.dispatch("click"); }
});
