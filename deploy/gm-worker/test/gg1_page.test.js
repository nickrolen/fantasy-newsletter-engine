// GG1's click-through, without a browser (GP1's harness: test/fake_dom.js): the real chat page (public/app.js) against
// the real Worker (src/index.js). A move is priced; the result is the engine's own (test/gg1_cards.json, two players back
// from IL, sixteen pairings): the card's week rows and grid are doing nothing, then only this move; a tap on "Activate
// him, cut ..." redraws the grid and the week rows; a reload opens the stored card with its choices. Made-up league.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { makeDocument } from "./fake_dom.js";

const W = new URL("../", import.meta.url);
const worker = (await import(new URL("src/index.js", W))).default;
const { sha256, normInvite } = await import(new URL("src/index.js", W));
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

const CARDS = JSON.parse(readFileSync(new URL("test/gg1_cards.json", W), "utf8"));

test("a priced move's card: the choices redraw its week rows, and survive a reload", { timeout: 120000 }, async () => {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
    .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
  await worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "999" },
    body: JSON.stringify({ schema: 1, built_at: "x", run: { id: "r", label: "the 6:04 AM run" }, league: { week: 1,
      move: { kind: "monday", effective: "2026-11-02", budget_week: 1 }, weeks: {} }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } }) }), env, ctx);
  page();
  await import(new URL("public/app.js?1", W));
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden, "the chat view", 20000);
  rounds = [[start, ...txt(0, "Not in your Advice."), ...tool(1, "p1", "propose_price", { moves: "Marcus: +Nurk Addams -Spare", why: "x" }), ...end("tool_use")],
    [start, ...txt(0, "Tap Price it."), ...end("end_turn")]];
  $("ta").value = "What about Nurk Addams for Spare?"; $("comp").dispatch("submit");
  await until(() => cards().length === 1 && env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n === 3, "the confirm card");
  cards()[0].querySelectorAll("button")[1].click();
  await until(() => cards().length === 2, "the pending card");
  const id = github[0].inputs.job;
  await runner(`/price_job/${id}`);
  assert.equal((await runner("/price_result", { job: id, verdict: "answered", summary: CARDS.move.summary, result: CARDS.move.result,
    run: "the 6:03 AM nightly run" })).stored, "done");
  rounds = [[start, ...txt(0, "A real gain."), ...end("end_turn")]];
  document.dispatch("visibilitychange");
  await until(() => env.DB.raw.prepare("SELECT delivered FROM price_jobs WHERE id = ?").get(id).delivered, "delivery and the ack");

  const look = (res) => {
    const only = CARDS.move.result.only;
    const row = (t) => res.querySelectorAll("tr").find((r) => r.textContent.startsWith(t)).textContent;
    const win = (i) => res.querySelectorAll("div.gd-w2")[i].children[1].textContent.replace("Win ", "");
    assert.match(res.textContent, /Title odds assume your injured players come back and are activated\./);
    for (const i of [0, 1, 2]) assert.ok(row(`Week ${only.weeks[i].week} win chance`).includes(win(i)));
    const was = [0, 1, 2].map(win);
    const tap = (card, n) => res.querySelectorAll("div.gd-card")[card].querySelectorAll("button.gd-ch")[n].click();
    tap(0, 1); tap(1, 2);                                    // the engine's pick for one, the next closest for the other
    const now = [0, 1, 2].map(win);
    assert.equal(now[0], was[0]);
    assert.notEqual(now[2], was[2]);
    for (const i of [0, 1, 2]) assert.ok(row(`Week ${only.weeks[i].week} win chance`).includes(now[i]), "the week rows follow the grid");
    assert.equal(res.querySelectorAll("div.gd-card")[0].querySelectorAll("button.gd-ch")[1].getAttribute("aria-pressed"), "true");
    const title = row("Title odds");
    tap(0, 0); tap(1, 0);                                    // back to leaving both in IL
    assert.deepEqual([0, 1, 2].map(win), was);
    assert.equal(row("Title odds"), title);                  // the title odds never move with a choice
  };
  look(cards()[1]);

  page();                                                    // a reload: the card from the stored, encrypted chat
  ls.set("gm-chat-seen", "1");
  await import(new URL("public/app.js?2", W));
  await until(() => !$("v-signin").hidden, "the sign-in view");
  $("who").children.find((b) => b.textContent === "Marcus").click();
  $("sp").value = "correct horse battery staple";
  $("signForm").dispatch("submit");
  await until(() => !$("v-chat").hidden && cards().length === 2, "the chat with its cards", 20000);
  look(cards()[1]);
});
