// FX7's click-through, without a browser (GP1's harness: test/fake_dom.js): the real page (public/app.js) against the real
// Worker, GitHub and Anthropic faked. The bug hunt's page findings: a page left open past midnight (E6), what's left of
// the month (D3), a pricing's read asked for again when Anthropic is busy (D12), a move that didn't go in on his card and
// the commissioner's ruling (D1), two offers that cross (D13). Made-up league.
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


const sql = (s, ...a) => env.DB.raw.prepare(s).all(...a);
const nowS = () => Math.floor(Date.now() / 1000);
const putSnap = (label = "the 6:04 AM run on Tue 12-22", o = {}) => worker.fetch(new Request(BASE + "/snapshot", { method: "POST",
  headers: { Authorization: "Bearer up", "Content-Length": "9999" }, body: JSON.stringify({ schema: 1, built_at: new Date().toISOString(), run: { id: "r", label },
    league: { week: 9, trade_deadline: "2099-03-04", weeks: { 9: ["2099-01-05", "2099-01-11"], 10: ["2099-01-12", "2099-01-18"] } },
    ledger: { last_entry: 10 }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} }, ...o }) }), env, ctx);

async function signUp(manager, code) {
  ls.delete("gm-chat-seen");                                  // a different phone: the setup view first
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, 'now', ?)")
    .run(await sha256(normInvite(code)), manager, nowS() + 3600);
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = code; $("p1").value = $("p2").value = `correct horse battery staple ${manager}`;
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden && !$("pleft").hidden, `${manager}'s chat view`, 20000);
}
const send = (t) => { $("ta").value = t; $("comp").dispatch("submit"); };
const seen = () => document.dispatch("visibilitychange");
const stored = () => sql("SELECT COUNT(*) AS n FROM messages")[0].n;
const day = pacificDay(Date.now());

test("the day, the month and the run on a page left open; a move that didn't go in, and the ruling; a read asked for again; crossing offers",
  { timeout: 120000 }, async () => {
try {
await putSnap();
page();
await import(new URL("public/app.js?fx7a", W));
await signUp("Dana", "DANA-M9XA-3PD8");
assert.match($("run").textContent, /^As of the 6:04 AM run on Tue 12-22$/);
assert.ok($("mleft").hidden, "over half the month left: nothing said");

// -- E6: he used all 40, and left the page open past midnight
env.DB.raw.prepare("INSERT INTO usage (manager, day, messages, cost_usd) VALUES ('Dana', ?, 40, 4.2)").run(day);
seen();
await until(() => $("used").textContent === "40 of 40 today", "the count, read again on coming back");
assert.equal($("mleft").textContent, "40.0% of this month's GM budget left"); assert.ok(!$("mleft").hidden);   // D3
send("One more?");
await until(() => $("msgs").textContent.includes("That's today's 40 messages"), "still today: no more");
assert.equal(anthropic.length, 0);
env.DB.raw.prepare("UPDATE usage SET day = ? WHERE manager = 'Dana'").run(day.slice(0, 8) + "00");      // midnight passes; same month
await putSnap("the 12:05 AM nightly run on Wed 12-23");
send("And now?");                                             // the page was never hidden: asked before saying no
await until(() => anthropic.length === 1 && stored() === 2, "sent: it is a new day");
assert.equal($("used").textContent, "1 of 40 today");
assert.equal($("run").textContent, "As of the 12:05 AM nightly run on Wed 12-23");
$("ta").value = "";

// -- D3: an answer's cost comes off what's left
rounds = [[{ type: "message_start", message: { usage: { input_tokens: 5, cache_creation_input_tokens: 280000, output_tokens: 1 } } }, ...txt(0, "Long."), ...end("end_turn")]];
send("A long one");
await until(() => stored() === 4, "answered");
assert.equal($("mleft").textContent, "30.0% of this month's GM budget left");
env.DB.raw.prepare("UPDATE usage SET cost_usd = 7.1 WHERE messages = 40").run();
seen();
await until(() => /used up: back on the 1st/.test($("mleft").textContent), "gone: said before he asks");
env.DB.raw.prepare("UPDATE usage SET cost_usd = 0").run();
seen();
await until(() => $("mleft").hidden, "a new month: nothing said");

// -- D1: his move, confirmed; then the ledger refuses it
env.MOVES_LIVE = "true"; env.COMMISSIONER = "Marcus";
rounds = [[start, ...tool(0, "m1", "propose_move", { move: "+Leo Vance -Kai Brandt", why: "he asked" }), ...end("tool_use")], [start, ...txt(0, "Checking."), ...end("end_turn")]];
send("Claim Vance for Brandt");
await until(() => cards().length === 1 && stored() === 7, "the move card");
const id = sql("SELECT id FROM moves")[0].id;
await runner("/move_checked", { job: id, verdict: "ok", result: { kind: "move", manager: "Dana", text: "Dana move: +Leo Vance -Kai Brandt", body: "+Leo Vance -Kai Brandt",
  when: "joins Mon 12-28", post_body: "Dana: +Leo Vance -Kai Brandt", players: ["Leo Vance", "Kai Brandt"], adds: ["Leo Vance"], warnings: [], valid_until: new Date(Date.now() + 9e5).toISOString() } });
seen();
await until(() => btn(cards()[0], "Confirm"), "the Confirm card");
btn(cards()[0], "Confirm").click();
await until(() => /^Move confirmed/.test(cards()[0].textContent) && stored() === 8, "confirmed, stored");
await runner("/move_applied", { move: id, verdict: "needs_nick", reason: "Leo Vance is on Tyler's roster", issue: 9 });
seen();
await until(() => /^It didn't go in/.test(cards()[0].textContent) && stored() === 9, "it says so, and the new ending is stored");
assert.match(cards()[0].textContent, /Leo Vance is on Tyler's roster\.GM #[A-Z2-9]{4}, .*Nick is ruling on it\.$/);
assert.ok(!cards()[0].textContent.includes("Nick will post it"));
assert.ok($("rulings").hidden, "the ruling isn't hers");
seen(); await new Promise((r) => setTimeout(r, 100));
assert.equal(stored(), 9, "stored once");

// -- D12: a pricing comes back while Anthropic is busy: the page asks again
rounds = [[start, ...tool(0, "p1", "propose_trade", { trade: "Dana trade Marcus: gives Ola Bright; gets Zed Sentinelle", why: "x" }), ...end("tool_use")], [start, ...txt(0, "Price it?"), ...end("end_turn")]];
send("What would that trade do?");
await until(() => cards().length === 2 && btn(cards()[1], "Price it"), "the confirm card");
await until(() => stored() === 12, "stored");
btn(cards()[1], "Price it").click();
await until(() => sql("SELECT COUNT(*) AS n FROM price_jobs")[0].n === 1 && cards().length === 3, "running");
const jid = sql("SELECT id FROM price_jobs")[0].id;
const card = { head: "Trade priced", from: "from Mon 12-28", cols: ["Dana", "Marcus"], sides: ["Dana gets Zed Sentinelle"], drops: [], rows: [], picks: [], foot: [] };
await runner("/price_result", { job: jid, verdict: "answered", summary: "SUM", run: "r", result: { kind: "trade", card, card_partner: card, summary_partner: "SP" } });
const calls = anthropic.length;
rounds = [[start, { type: "error", error: { type: "overloaded_error" } }], [start, ...txt(0, "It helps you, a little."), ...end("end_turn")]];
seen();
await until(() => $("msgs").textContent.includes("It helps you, a little."), "her GM's read, on the second try", 12000);
assert.equal(anthropic.length, calls + 2);
await until(() => stored() === 14 && sql("SELECT delivered AS d FROM price_jobs")[0].d, "the card and the read, stored and acked");

// -- D13: she's about to send it; Marcus's offer got in first, and her page hasn't looked
const foot = () => $("msgs").querySelectorAll("div.ofoot").at(-1);
await until(() => foot() && btn(foot(), "Send to Marcus"), "her Send button");
env.DB.raw.prepare("INSERT INTO offers (id, sender, receiver, pair, trade, job, state, created, until, expires, priced, chat_seen) VALUES (?, 'Marcus', 'Dana', 'Dana|Marcus', ?, 'j', 'open', ?, '2099-01-05', 4070908800, '{}', 'x')")
  .run("OOOOOOOOOOOOOOOOOOOOOO", "Marcus trade Dana: gives Leo Vance; gets Kai Brandt", nowS());
btn(foot(), "Send to Marcus").click();
await until(() => /Marcus sent you an offer first: look at it, then send yours as your counter\./.test(foot().textContent), "refused, and why");
assert.ok(btn(foot(), "Send to Marcus as your counter"), "the button says what it does now");
assert.equal($("ochip").textContent, "1 offer waiting");
assert.equal(sql("SELECT state FROM offers")[0].state, "open");
btn(foot(), "Send to Marcus as your counter").click();
await until(() => sql("SELECT state FROM offers WHERE job = 'j'")[0].state === "countered", "sent as her counter");

// -- D1: the commissioner's page: the ruling
$("mOut").dispatch("click");
await until(() => !$("v-signin").hidden, "signed out");
page();
await import(new URL("public/app.js?fx7b", W));
await signUp("Marcus", "MARC-M9XA-3PD8");
await until(() => !$("rulings").hidden, "the move waiting for his ruling");
assert.match($("rulings").textContent, /^Dana's move didn't go in\+ Leo Vance − Kai Brandt Leo Vance is on Tyler's roster\.GM #[A-Z2-9]{4}, .*Until you rule, nobody else can claim him\./);
btn($("rulings"), "It doesn't count").click();
await until(() => $("rulings").hidden && !$("rulings").textContent, "ruled: the card goes");
assert.equal(sql("SELECT state FROM moves WHERE id = ?", id)[0].state, "ruled_out");
} finally { $("mOut")?.dispatch("click"); }
});
