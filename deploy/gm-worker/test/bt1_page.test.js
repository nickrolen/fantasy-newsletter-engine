// BT1's click-through, without a browser (t2_page.test.js's harness): the real chat page (public/app.js + bets_ui.js) on
// the fake DOM against the real Worker, a fake Anthropic, a made-up league. Marcus opens the hub's Bet link
// (#bet=<moneyline>): the slip opens (Tyler's side greyed: his own team), he picks Marcus −140 and $20 (risk $20.00, win
// $14.29) and sends it to the league. Dana's page: "Bets · 1 waiting for you", the card from her side (risk $14.29 to
// win $20.00, taking Tyler at +140), Accept -> matched. Tyler's page: the matched bet (league-visible), no buttons; his GM
// fills a slip (propose_bet: Tyler to be League Champion, $10) and nothing is sent until his tap. With BETS_LIVE off the
// page shows no Bets line at all.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { makeDocument } from "./fake_dom.js";

const W = new URL("../", import.meta.url);
const worker = (await import(new URL("src/index.js", W))).default;
const { sha256, normInvite } = await import(new URL("src/index.js", W));
const { pacificDay } = await import(new URL("src/bets.js", W));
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
  ANTHROPIC_API_KEY: "k", UPLOAD_TOKEN: "up", HUB_URL: "https://nickrolen.github.io/newsletter-hub/", BETS_LIVE: "true",
  COMMISSIONER: "Marcus" };
const ctx = { waitUntil: () => {} };
const BASE = "https://gm.test";

const sse = (evs) => new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(evs.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join(""))); c.close(); } });
const start = { type: "message_start", message: { usage: { input_tokens: 5, output_tokens: 1 } } };
const txt = (i, t) => [{ type: "content_block_start", index: i, content_block: { type: "text", text: "" } }, { type: "content_block_delta", index: i, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: i }];
const tool = (i, id, name, input) => [{ type: "content_block_start", index: i, content_block: { type: "tool_use", id, name, input: {} } }, { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input) } }, { type: "content_block_stop", index: i }];
const end = (r) => [{ type: "message_delta", delta: { stop_reason: r }, usage: { output_tokens: 9 } }];
let rounds = [];

globalThis.fetch = async (url, init = {}) => {
  url = String(url);
  if (url.startsWith("https://api.anthropic.com/")) return new Response(sse(rounds.shift() || [start, ...txt(0, "OK."), ...end("end_turn")]), { status: 200 });
  const h = new Headers(init.headers || {});
  if (url.startsWith("/")) { h.set("Origin", BASE); url = BASE + url; }
  if (init.body !== undefined) h.set("Content-Length", String(Buffer.byteLength(init.body)));
  h.set("CF-Connecting-IP", "198.51.100.9");
  return worker.fetch(new Request(url, { method: init.method || "GET", headers: h, body: init.body }), env, ctx);
};

let ls = new Map();
const loc = { hash: "", pathname: "/", search: "" };
function page(hash = "") {
  globalThis.document = makeDocument();
  globalThis.localStorage = { getItem: (k) => ls.get(k) ?? null, setItem: (k, v) => ls.set(k, String(v)) };
  globalThis.matchMedia = () => ({ matches: false });
  globalThis.requestAnimationFrame = (f) => setTimeout(f, 0);
  globalThis.cancelAnimationFrame = (t) => clearTimeout(t);
  globalThis.DOMParser = class { parseFromString() { throw new Error("no charts here"); } };
  loc.hash = hash;
  globalThis.location = loc;
  globalThis.history = { replaceState: () => { loc.hash = ""; } };
  const html = readFileSync(new URL("public/index.html", W), "utf8");
  for (const m of html.matchAll(/<(\w+)[^>]*\bid="([\w-]+)"([^>]*)>/g)) {
    const n = document.getElementById(m[2]);
    n.hidden = /\shidden[\s>]/.test(m[0]);
  }
  return document;
}
const until = async (f, what, ms = 8000) => { const t = Date.now(); while (!(await f())) { if (Date.now() - t > ms) throw new Error("timed out: " + what); await new Promise((r) => setTimeout(r, 20)); } };
const $ = (id) => document.getElementById(id);
const btn = (root, label) => root.querySelectorAll("button").find((b) => b.textContent === label) || null;
const ok = (msg) => console.log("ok  " + msg);

const TODAY = pacificDay(Date.now());
const markets = { schema: 1, run: "gh-1-1", today: TODAY, first_tip: new Date(Date.now() + 6 * 3600e3).toISOString(), cap_dollars: 50,
  custom_days: 7, line: { week: 9, as_of: "x" },
  matchups: [{ id: "Marcus|Tyler", week: 9, a: "Marcus", b: "Tyler", spread: { a: -38.5, b: 38.5 }, total: 3410,
    ml: { a: -140, b: 140 }, win: { a: 58.4, b: 41.6 }, open: true, why: "" }],
  season: [{ id: "title", label: "League Champion", ends: "2099-02-07", as_of: "x", sides: [
    { m: "Marcus", chance: 41.2, yes: 145, no: -145, open: true }, { m: "Tyler", chance: 30.5, yes: 230, no: -230, open: true }] }],
  custom_only: [] };
const putSnap = () => worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "9999" },
  body: JSON.stringify({ schema: 1, built_at: new Date().toISOString(), run: { id: "r", label: "the run" }, league: { week: 9 },
    teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} }, bets: markets }) }), env, ctx);

async function signUp(manager, code) {
  ls.delete("gm-chat-seen");
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, 'now', ?)")
    .run(await sha256(normInvite(code)), manager, Math.floor(Date.now() / 1000) + 3600);
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = code; $("p1").value = $("p2").value = `correct horse battery staple ${manager}`;
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden, `${manager}'s chat view`, 20000);
}
const slipCard = () => $("bets").querySelector("div.bslip");
const betCards = () => $("bets").querySelectorAll("div.bcard");

test("bets on the real page and Worker: the hub's link opens the slip, Send, Dana accepts, Tyler sees it, his GM's slip", { timeout: 120000 }, async () => {
try {
await putSnap();

// ---------------------------------------------------------------- Marcus: the hub's Bet link, the slip, Send
page("#bet=" + encodeURIComponent("m:9:Marcus|Tyler:moneyline"));
await import(new URL("public/app.js?bt1a", W));
await signUp("Marcus", "MARC-M9XA-3PD8");
await until(() => !$("bets").hidden && slipCard(), "the slip from the hub's link");
assert.equal(loc.hash, "", "the fragment goes, once");
let s = slipCard();
assert.match(s.textContent, /^New betWeek 9 · Marcus v Tyler · MoneylineMoneyline · Marcus 58\.4%/);
assert.deepEqual(s.querySelectorAll("div.bseg")[0].querySelectorAll("button").map((b) => [b.textContent, b.disabled]),
  [["Marcus −140", false], ["Tyler +140", true]]);
assert.match(s.textContent, /You can't bet against your own team\./);
btn(s, "Marcus −140").click();
btn(slipCard(), "$20").click();
s = slipCard();
assert.deepEqual(s.querySelectorAll("div.btile").map((t) => t.textContent), ["You risk$20.00", "You win$14.29"]);
assert.match(s.textContent, /Neither of you can lose more than \$50\./);
assert.match(s.textContent, /Record only\. Settled with the season's money in April\./);
btn(s, "Send to the league").click();
await until(() => env.DB.raw.prepare("SELECT COUNT(*) n FROM bets").get().n === 1 && !slipCard(), "the proposal");
const b = env.DB.raw.prepare("SELECT * FROM bets").get();
assert.deepEqual([b.proposer, b.side, b.odds, b.stake_cents, b.receiver, b.state], ["Marcus", "a", -140, 2000, null, "open"]);
await until(() => /Bets · 1 open/.test($("bets").textContent) && betCards().length === 1, "his card");
assert.match(betCards()[0].textContent, /^Your bet · open to anyoneYou bet Marcus to beat Tyler, −140, \$20\./);
assert.ok(btn(betCards()[0], "Withdraw"));
ok("Marcus: the hub's link opens the slip (Tyler's side greyed), Marcus −140 $20: risk $20.00, win $14.29, sent");
$("mOut").dispatch("click");
await until(() => !$("v-signin").hidden, "signed out");

// ---------------------------------------------------------------- Dana: the card from her side, Accept
page();
await import(new URL("public/app.js?bt1b", W));
await signUp("Dana", "DANA-M9XA-3PD8");
await until(() => /Bets · 1 waiting for you/.test($("bets").textContent) && betCards().length === 1, "Dana's line and card");
let c = betCards()[0];
assert.match(c.textContent, /^Bet proposedMarcus bets Marcus to beat Tyler, −140, \$20\./);
assert.deepEqual(c.querySelectorAll("div.btile").map((t) => t.textContent), ["You'd risk$14.29", "To win$20.00"]);
assert.match(c.textContent, /You'd be taking Tyler to beat Marcus at \+140\. Open to anyone: the first to accept takes it\./);
assert.deepEqual(c.querySelectorAll("button").map((x) => x.textContent), ["Accept", "Counter", "Decline"]);
btn(c, "Accept").click();
await until(() => env.DB.raw.prepare("SELECT state FROM bets").get().state === "matched", "matched");
await until(() => /Bet matched/.test(betCards()[0]?.textContent || ""), "the matched card");
assert.match(betCards()[0].textContent, /Marcus bets Marcus to beat Tyler, −140, \$20; Dana takes Tyler to beat Marcus\./);
assert.equal(betCards()[0].querySelectorAll("button").length, 0);
ok("Dana: Bets · 1 waiting for you; risk $14.29 to win $20.00 (Tyler at +140); Accept -> matched");
$("mOut").dispatch("click");
await until(() => !$("v-signin").hidden, "Dana signed out");

// ---------------------------------------------------------------- Tyler: the matched bet; his GM fills a slip
page();
await import(new URL("public/app.js?bt1c", W));
await signUp("Tyler", "TYLE-M9XA-3PD8");
await until(() => betCards().length === 1, "Tyler sees the matched bet");
assert.match(betCards()[0].textContent, /Bet matched/);
assert.equal(betCards()[0].querySelectorAll("button").length, 0);
rounds = [[start, ...txt(0, "Here's the slip."), ...tool(1, "b1", "propose_bet", { market: "s:title:Tyler", side: "yes", stake: 10 }), ...end("tool_use")],
  [start, ...txt(0, "Tap Send if it looks right."), ...end("end_turn")]];
$("ta").value = "Put $10 on me to win the title"; $("comp").dispatch("submit");
await until(() => slipCard(), "the GM's slip");
s = slipCard();
assert.match(s.textContent, /League Champion · Tyler 30\.5%/);
assert.deepEqual(s.querySelectorAll("div.bseg")[0].querySelectorAll("button").map((x) => [x.textContent, x.disabled, x.getAttribute("aria-pressed")]),
  [["Yes +230", false, "true"], ["No −230", true, "false"]]);
assert.deepEqual(s.querySelectorAll("div.btile").map((t) => t.textContent), ["You risk$10.00", "You win$23.00"]);
assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM bets").get().n, 1, "the GM sends nothing");
btn(s, "Send to the league").click();
await until(() => env.DB.raw.prepare("SELECT COUNT(*) n FROM bets").get().n === 2, "Tyler's tap");
ok("Tyler: the matched bet, no buttons; his GM's slip (Yes +230, No greyed, $10 -> $23.00) sends only on his tap");
$("mOut").dispatch("click");
await until(() => !$("v-signin").hidden, "Tyler signed out");

// ---------------------------------------------------------------- off: no line at all
env.BETS_LIVE = "false";
page("#bet=" + encodeURIComponent("m:9:Marcus|Tyler:total"));
await import(new URL("public/app.js?bt1d", W));
await signUp("Jordan", "JORD-M9XA-3PD8");
await new Promise((r) => setTimeout(r, 300));
assert.ok($("bets").hidden);
assert.ok(!document.body.textContent.includes("Bets"));
ok("BETS_LIVE off: no Bets line, the hub's link opens nothing");
} finally { for (const n of document?.byId?.values?.() || []) n.listeners = {}; }
});
