// GM5's click-through, without a browser (GP1's harness: test/fake_dom.js): the real chat page (public/app.js) against
// the real Worker (src/index.js), with moves OFF (the journal is live whatever MOVES_LIVE says). Made-up league; Marcus is
// the commissioner. His journal (pushed) is in his GM's prompt; the GM offers a line; the card shows it with Cancel /
// Save; Save: the receipt and entry.yml's dispatch (the id only); "Saving"; the apply's callback; "Saved to your
// journal: GM #…."; the outcome stored encrypted; the GM sees the cards as text; a reload; a refused line; Cancel.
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
  ANTHROPIC_API_KEY: "k", UPLOAD_TOKEN: "up", GITHUB_DISPATCH_TOKEN: "gh", HUB_URL: "https://nickrolen.github.io/newsletter-hub/",
  MOVES_LIVE: "false", COMMISSIONER: "Marcus" };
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
  if (url.startsWith("https://api.github.com/")) { github.push({ url, ...JSON.parse(init.body) }); return new Response(null, { status: 204 }); }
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
  const html = readFileSync(new URL("public/index.html", W), "utf8");
  for (const m of html.matchAll(/<(\w+)[^>]*\bid="([\w-]+)"([^>]*)>/g)) {
    const n = document.getElementById(m[2]);
    n.hidden = /\shidden[\s>]/.test(m[0]);
  }
  return document;
}
const until = async (f, what, ms = 8000) => { const t = Date.now(); while (!(await f())) { if (Date.now() - t > ms) throw new Error("timed out: " + what); await new Promise((r) => setTimeout(r, 20)); } };
const $ = (id) => document.getElementById(id);
const cards = () => $("msgs").querySelectorAll("div.gmcard");
const stored = () => env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n;
const ok = (msg) => console.log("ok  " + msg);
// GM5: the page ignores a visibilitychange while it's busy (storing the answer); the poll that would catch it is
// 10 s away, past until's 8 s. So the event is sent until it takes (as GP1's Not now is tapped until it takes).
const seenUntil = async (f, what) => until(() => { if (f()) return true; document.dispatch("visibilitychange"); return false; }, what);
const tapUntil = async (btnText, i, f, what) => until(() => {
  const b = cards()[i]?.querySelectorAll("button").find((x) => x.textContent === btnText);
  if (b && !b.disabled) b.click();
  return f();
}, what);
const _unused = (text, players, adds, extra = {}) => ({ verdict: "ok", kind: "move", manager: "Marcus", text,
  body: text.replace(/^Marcus move: /, ""), what: "claim, joins Mon 12-14", when: "joins Mon 12-14 · uses your week-7 add (0 left)",
  post_body: `Marcus: ${text.replace(/^Marcus move: /, "")} (claim, joins Mon 12-14)`, joins: "2026-12-14", claim_week: 7,
  window_week: 8, adds, adds_left: 0, il_slot: [], players, warnings: [], checks: [],
  checked_at: new Date().toISOString(), valid_until: new Date(Date.now() + 900e3).toISOString(), ...extra });


test("the journal on the real page and Worker (moves off)", { timeout: 120000 }, async () => {
try {
env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
  .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
await worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "999" },
  body: JSON.stringify({ schema: 1, built_at: "x", run: { id: "r", label: "the 6:04 AM run" }, ledger: { last_entry: 40 },
    league: { week: 7, move: { kind: "chat", effective: "2026-12-14", budget_week: 7 } }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } }) }), env, ctx);
const pushed = await runner("/journal", { manager: "Marcus", lines: ["- 2026-12-01 08:00 Pacific · [trade] · Nick · Offered a guard for a big (#5)"], built_at: "2026-12-07T08:00:00-08:00" });
assert.equal(pushed.stored, 1);

page();
let app = await import(new URL("public/app.js?gm5a", W));
await until(() => !$("v-setup").hidden, "the setup view");
$("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
$("setupForm").dispatch("submit");
await until(() => !$("v-chat").hidden, "the chat view", 20000);

// -- he asks; his journal is in his prompt; the GM offers a line: the card shows it with Cancel / Save
rounds = [[start, ...txt(0, "Your journal has the guard-for-a-big offer."), ...tool(1, "j1", "propose_journal", { line: "Journal: [decision] Hold the stash all week" }), ...end("tool_use")],
  [start, ...txt(0, "Here's the line for your journal."), ...end("end_turn")]];
$("ta").value = "What's in my journal? And note that I'm holding the stash all week";
$("comp").dispatch("submit");
await until(() => cards().length === 1 && stored() === 3, "the journal card, stored");
assert.ok(anthropic[0].system[2].text.includes("Offered a guard for a big (#5)"));
assert.ok(anthropic[0].tools.some((t) => t.name === "propose_journal") && !anthropic[0].tools.some((t) => t.name === "propose_move"));
assert.match(cards()[0].textContent, /^Save to your journal\?Journal: \[decision\] Hold the stash all week/);
assert.deepEqual(cards()[0].querySelectorAll("button").map((b) => b.textContent), ["Cancel", "Save"]);
assert.equal(github.length, 0);
ok("his journal in his prompt; the GM offers a line: the card shows it with Cancel / Save; nothing dispatched");

// -- Save: the receipt; entry.yml with the id only; Saving
cards()[0].querySelectorAll("button")[1].click();
await until(() => /^Saving/.test(cards()[0].textContent) && github.length === 1, "Saving");
const id = github[0].inputs.move;
assert.match(github[0].url, /workflows\/entry\.yml\/dispatches$/); assert.deepEqual(github[0].inputs, { move: id });
const code = env.DB.raw.prepare("SELECT code FROM moves WHERE id = ?").get(id).code;
assert.match(code, /^[A-Z2-9]{4}$/);
assert.match(cards()[0].textContent, /About a minute\./);
ok(`Save: receipt GM #${code}; entry.yml dispatched with the id only; the card says Saving`);

// -- the run applies it and calls back: Saved
const job = await runner(`/move_job/${id}`);
assert.deepEqual([job.purpose, job.kind, job.text], ["apply", "journal", "Journal: [decision] Hold the stash all week"]);
await runner("/move_applied", { move: id, verdict: "applied" });
await seenUntil(() => new RegExp(`Saved to your journal: GM #${code}\\.`).test(cards()[0].textContent), "Saved");
await until(() => stored() === 4, "how it ended, stored");
assert.equal(cards()[0].querySelectorAll("button").length, 0);
assert.ok(!/group chat/.test(cards()[0].textContent));
ok(`the apply's callback: "Saved to your journal: GM #${code}."; no group-chat post`);

// -- what's stored: ciphertext that opens to the cards; the GM sees them as text
const acct = env.DB.raw.prepare("SELECT salt FROM accounts").get();
const { key } = await deriveKeys("correct horse battery staple", acct.salt);
const rows = env.DB.raw.prepare("SELECT role, iv, ct FROM messages ORDER BY id").all();
assert.ok(rows.every((t) => !/stash/.test(t.ct)));
const opened = [];
for (const t of rows) opened.push(await openCt(key, t.iv, t.ct, aadFor("Marcus", t.role)));
assert.deepEqual(opened.map((t) => parseCard(t)?.kind || null), [null, null, "journal", "jdone"]);
assert.equal(env.DB.raw.prepare("SELECT text FROM moves WHERE id = ?").get(id).text, "");     // the line left D1
rounds = [[start, ...txt(0, "Saved."), ...end("end_turn")]];
$("ta").value = "Did it save?"; $("comp").dispatch("submit");
await until(() => stored() === 6, "a question after");
const sent = JSON.stringify(anthropic.at(-1).messages);
assert.ok(sent.includes("[Offered a journal line: Journal: [decision] Hold the stash all week]"));
assert.ok(sent.includes(`[He saved it to his journal (GM #${code}): Journal: [decision] Hold the stash all week]`));
ok("stored encrypted (question, answer, journal card, its outcome); the GM sees them as text");

// -- a reload: the card still says Saved (from the stored outcome; the Worker blanked the line)
page();
ls.set("gm-chat-seen", "1");
app = await import(new URL("public/app.js?gm5b", W));
await until(() => !$("v-signin").hidden, "the sign-in view");
$("who").children.find((b) => b.textContent === "Marcus").click();
$("sp").value = "correct horse battery staple";
$("signForm").dispatch("submit");
await until(() => !$("v-chat").hidden && cards().length === 1, "the chat with its card", 20000);
await until(() => new RegExp(`Saved to your journal: GM #${code}`).test(cards()[0].textContent), "Saved after the reload");
assert.match(cards()[0].textContent, /Journal: \[decision\] Hold the stash all week/);
ok("reload: the card still shows the line and Saved");

// -- a line the engine refuses: "Not saved:" and its reason
rounds = [[start, ...tool(0, "j2", "propose_journal", { line: "Journal: [plan] Something" }), ...end("tool_use")], [start, ...txt(0, "Here."), ...end("end_turn")]];
$("ta").value = "Journal that"; $("comp").dispatch("submit");
await until(() => cards().length === 2 && stored() === 9, "the second journal card");
await tapUntil("Save", 1, () => github.length === 2, "Save");
const id2 = github[1].inputs.move;
await runner("/move_applied", { move: id2, verdict: "refused", reason: "[plan] is not a tag (decision, goal, trade, watch, note)." });
await seenUntil(() => /Not saved: \[plan\] is not a tag/.test(cards()[1].textContent), "Not saved");
ok("a refused line: \"Not saved: [plan] is not a tag (decision, goal, trade, watch, note).\"");

// -- Cancel
rounds = [[start, ...tool(0, "j3", "propose_journal", { line: "Journal: never mind" }), ...end("tool_use")], [start, ...txt(0, "Here."), ...end("end_turn")]];
await until(() => stored() >= 10, "the refusal stored");
$("ta").value = "Journal this too"; $("comp").dispatch("submit");
await until(() => cards().length === 3, "the third journal card");
await tapUntil("Cancel", 2, () => /^Cancelled/.test(cards()[2].textContent), "Cancelled");
assert.equal(github.length, 2);
ok("Cancel: the card says Cancelled; nothing dispatched");
} finally {
  env.DB.raw.exec("UPDATE moves SET state = 'cancelled' WHERE state IN ('checking', 'checked', 'confirmed')");
  document.dispatch("visibilitychange");
}
});
