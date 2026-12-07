// GM4's click-through, without a browser (GP1's harness: test/fake_dom.js): the real chat page (public/app.js)
// against the real Worker (src/index.js), node:sqlite as D1, a Map as KV, fake GitHub and Anthropic; the check
// and the apply jobs played by calls to the runner's routes. Made-up league. The GM proposes a move; the card says
// Checking; the check comes back; the Confirm card (Cancel / Confirm, can't be undone); Confirm: the receipt and the
// apply's dispatch (the id only); "Done: GM #…, … Nick will post it in the group chat."; how it ended stored
// encrypted; the GM sees the cards as text; a reload; a refusal in the ledger's words; an expired card and Check again.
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
  MOVES_LIVE: "true" };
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
const checkResult = (text, players, adds, extra = {}) => ({ verdict: "ok", kind: "move", manager: "Marcus", text,
  body: text.replace(/^Marcus move: /, ""), what: "claim, joins Mon 12-14", when: "joins Mon 12-14 · uses your week-7 add (0 left)",
  post_body: `Marcus: ${text.replace(/^Marcus move: /, "")} (claim, joins Mon 12-14)`, joins: "2026-12-14", claim_week: 7,
  window_week: 8, adds, adds_left: 0, il_slot: [], players, warnings: [], checks: [],
  checked_at: new Date().toISOString(), valid_until: new Date(Date.now() + 900e3).toISOString(), ...extra });

test("moves through the GM on the real page and Worker", { timeout: 120000 }, async () => {
try {
env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
  .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
await worker.fetch(new Request(BASE + "/snapshot", { method: "POST", headers: { Authorization: "Bearer up", "Content-Length": "999" },
  body: JSON.stringify({ schema: 1, built_at: "x", run: { id: "r", label: "the 6:04 AM run" }, ledger: { last_entry: 40 },
    league: { week: 7, move: { kind: "chat", effective: "2026-12-14", budget_week: 7 } }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } }) }), env, ctx);

page();
let app = await import(new URL("public/app.js?gm4a", W));
await until(() => !$("v-setup").hidden, "the setup view");
$("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
$("setupForm").dispatch("submit");
await until(() => !$("v-chat").hidden, "the chat view", 20000);

// -- the GM proposes a move: the card says Checking; the check job is dispatched with the id and the kind only
rounds = [[start, ...txt(0, "Chet's out all of next week and your IL slot is open."), ...tool(1, "m1", "propose_move", { move: "+Chet Holmgren to IL", why: "he asked" }), ...end("tool_use")],
  [start, ...txt(0, "Checking it with the league's rules now."), ...end("end_turn")]];
$("ta").value = "Claim Chet into my open IL slot";
$("comp").dispatch("submit");
await until(() => cards().length === 1 && stored() === 3, "the move card, stored");
assert.match(cards()[0].textContent, /^Checking\+ Chet Holmgren to IL About a minute\. You can keep chatting; the card lands here\./);
assert.equal(github.length, 1);
assert.match(github[0].url, /workflows\/ask\.yml\/dispatches$/);
const id = github[0].inputs.job;
assert.deepEqual(github[0].inputs, { job: id, kind: "check" });
assert.ok(anthropic[0].tools.some((t) => t.name === "propose_move"));
ok("the GM proposes: the card says Checking; ask.yml dispatched with the id and kind only; stored as 3 turns");

// -- the check job
const job = await runner(`/move_job/${id}`);
assert.equal(job.text, "Marcus move: +Chet Holmgren to IL");
await runner("/move_checked", { job: id, verdict: "ok", result: checkResult("Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]) });
await seenUntil(() => /Confirm this move\?/.test(cards()[0].textContent), "the Confirm card");
const c = cards()[0];
assert.match(c.textContent, /joins Mon 12-14 · uses your week-7 add \(0 left\) · can't be undone/);
assert.deepEqual(c.querySelectorAll("button").map((b) => b.textContent), ["Cancel", "Confirm"]);
assert.match(c.textContent, /Good until \d{1,2}:\d\d [AP]M\./);
ok("the check came back: the Confirm card (Cancel / Confirm, can't be undone, good for 15 minutes)");

// -- Confirm: the receipt; the apply dispatched with the receipt's id; Done
c.querySelectorAll("button")[1].click();
await until(() => /Done: GM #[A-Z2-9]{4}, \d{1,2}:\d\d [AP]M\. Nick will post it in the group chat\./.test(cards()[0].textContent), "Done");
assert.equal(github.length, 2);
assert.match(github[1].url, /workflows\/entry\.yml\/dispatches$/); assert.deepEqual(github[1].inputs, { move: id });
const code = env.DB.raw.prepare("SELECT code FROM moves WHERE id = ?").get(id).code;
assert.match(cards()[0].textContent, new RegExp(`GM #${code}`));
assert.equal(cards()[0].querySelectorAll("button").length, 0);
await until(() => stored() === 4, "how it ended, stored");
ok(`Confirm: receipt GM #${code}; entry.yml dispatched with the id only; "Done: …. Nick will post it in the group chat."`);

// -- the apply's callback (the run applied it, opened Nick's issue)
await runner(`/move_job/${id}`);
await runner("/move_applied", { move: id, verdict: "applied", entry_id: 41, issue: 57 });

// -- what's stored: ciphertext that opens to the cards; the GM sees them as text
const acct = env.DB.raw.prepare("SELECT salt FROM accounts").get();
const { key } = await deriveKeys("correct horse battery staple", acct.salt);
const rows = env.DB.raw.prepare("SELECT role, iv, ct FROM messages ORDER BY id").all();
assert.ok(rows.every((t) => !/Chet/.test(t.ct)));
const opened = [];
for (const t of rows) opened.push(await openCt(key, t.iv, t.ct, aadFor("Marcus", t.role)));
assert.deepEqual(opened.map((t) => parseCard(t)?.kind || null), [null, null, "move", "mdone"]);
rounds = [[start, ...txt(0, "It's done."), ...end("end_turn")]];
$("ta").value = "Is it done?"; $("comp").dispatch("submit");
await until(() => stored() === 6, "a question after");
const sent = JSON.stringify(anthropic.at(-1).messages);
assert.ok(sent.includes("[Proposed a move through the GM: +Chet Holmgren to IL]"));
assert.ok(sent.includes(`[He confirmed the move +Chet Holmgren to IL: GM #${code} at `));
assert.ok(!sent.includes("gm-card") && !sent.includes("\\u0001"));
assert.match(anthropic.at(-1).system[2].text, new RegExp(`Pending moves[\\s\\S]*GM #${code}`));
ok("stored encrypted (question, answer, move card, its outcome); the GM sees them as text and the pending receipt");

// -- a reload: the card says Done from the stored turns
page();
ls.set("gm-chat-seen", "1");
app = await import(new URL("public/app.js?gm4b", W));
await until(() => !$("v-signin").hidden, "the sign-in view");
$("who").children.find((b) => b.textContent === "Marcus").click();
$("sp").value = "correct horse battery staple";
$("signForm").dispatch("submit");
await until(() => !$("v-chat").hidden && cards().length === 1, "the chat with its card", 20000);
await until(() => new RegExp(`Done: GM #${code}`).test(cards()[0].textContent), "Done after the reload");
ok("reload: the card still says Done");

// -- a refusal: the ledger's words, no button
rounds = [[start, ...tool(0, "m2", "propose_move", { move: "+Sam Free -Theo Banks", why: "x" }), ...end("tool_use")], [start, ...txt(0, "Checking."), ...end("end_turn")]];
$("ta").value = "Add Sam Free for Theo Banks"; $("comp").dispatch("submit");
await until(() => cards().length === 2 && github.length === 3, "the second move card");
const id2 = github[2].inputs.job;
await runner(`/move_job/${id2}`);
await runner("/move_checked", { job: id2, verdict: "refused", result: { verdict: "refused", reason: "Marcus has used 3 of 3 adds in week 7" } });
await seenUntil(() => /Not allowed/.test(cards()[1].textContent), "the refusal");
assert.match(cards()[1].textContent, /Marcus has used 3 of 3 adds in week 7\./);
assert.equal(cards()[1].querySelectorAll("button").length, 0);
ok("a refusal: the ledger's words on the card, no button");

// -- an expired card, and Check again (the same move, a new check at the end of the chat)
rounds = [[start, ...tool(0, "m3", "propose_move", { move: "IL+Theo Banks", why: "x" }), ...end("tool_use")], [start, ...txt(0, "Checking."), ...end("end_turn")]];
await until(() => stored() >= 10, "the refusal stored");
$("ta").value = "Put Theo in IL at the window"; $("comp").dispatch("submit");
await until(() => cards().length === 3 && github.length === 4, "the third move card");
const id3 = github[3].inputs.job;
await runner(`/move_job/${id3}`);
await runner("/move_checked", { job: id3, verdict: "ok", result: checkResult("Marcus move: IL+Theo Banks", ["Theo Banks"], [],
  { when: "at the Mon 12-14 window · no add used" }) });
env.DB.raw.prepare("UPDATE moves SET valid_until = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 1, id3);
await seenUntil(() => /Check again/.test(cards()[2].textContent), "the expired card");
await tapUntil("Check again", 2, () => cards().length === 4, "Check again");
assert.equal(github.length, 5); assert.equal(github[4].inputs.kind, "check");
assert.match(cards()[2].textContent, /Checked again below\./);
assert.match(cards()[3].textContent, /^Checking/);
ok("an expired card: Check again starts a new check of the same move, below");
} finally {
  // nothing left to poll for: the page's 10-second timer stops, and the test process can end
  env.DB.raw.exec("UPDATE moves SET state = 'cancelled' WHERE state IN ('checking', 'checked')");
  document.dispatch("visibilitychange");
}
});
