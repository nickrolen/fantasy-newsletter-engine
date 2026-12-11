// ID2's click-through, without a browser (GP1's harness: test/fake_dom.js): the real chat page (public/app.js) against the
// real Worker (src/index.js), moves OFF. Made-up league; Marcus is the commissioner. The nightly pushes three flag cards
// (a passed return date with no date in the news, an inert one, a rest pattern); the hub's "In your GM" link (#cards)
// opens the line on the first draw ("Waiting for you · 3"); each card shows the flag's words and one button per choice
// with its exact phone-entry line. A choice's Save: the receipt, entry.yml with the id only, "Saving" with the line;
// the callback: "Saved: Rest: Alpha Player b2b (GM #…)." Keep: "Kept as is (GM #…)." Nothing goes into a chat.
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
  ANTHROPIC_API_KEY: "k", UPLOAD_TOKEN: "up", GITHUB_DISPATCH_TOKEN: "gh", HUB_URL: "https://nickrolen.github.io/newsletter-hub/",
  MOVES_LIVE: "false", COMMISSIONER: "Marcus" };
const ctx = { waitUntil: () => {} };
const BASE = "https://gm.test";
const github = [];

globalThis.fetch = async (url, init = {}) => {
  url = String(url);
  if (url.startsWith("https://api.github.com/")) { github.push({ url, ...JSON.parse(init.body) }); return new Response(null, { status: 204 }); }
  if (url.startsWith("https://api.anthropic.com/")) throw new Error("no model call in this test");
  const h = new Headers(init.headers || {});
  if (url.startsWith("/")) { h.set("Origin", BASE); url = BASE + url; }
  if (init.body !== undefined) h.set("Content-Length", String(Buffer.byteLength(init.body)));
  h.set("CF-Connecting-IP", "198.51.100.9");
  return worker.fetch(new Request(url, { method: init.method || "GET", headers: h, body: init.body }), env, ctx);
};
const runner = (path, body) => worker.fetch(new Request(BASE + path, { method: body ? "POST" : "GET",
  headers: { Authorization: "Bearer up", "Content-Type": "application/json", ...(body ? { "Content-Length": String(Buffer.byteLength(JSON.stringify(body))) } : {}) },
  body: body ? JSON.stringify(body) : undefined }), env, ctx).then((r) => r.json());

const ls = new Map();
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
const dcards = () => $("drafts").querySelectorAll("div.dcard");
const seenUntil = async (f, what) => until(() => { if (f()) return true; document.dispatch("visibilitychange"); return false; }, what);
const ok = (msg) => console.log("ok  " + msg);
const ESPN = "https://www.espn.com/nba/story/_/id/1/x";
const until3 = () => new Date(Date.now() + 3 * 86400e3).toISOString();


const flagCard = (key, over) => ({ key, card: "flag", flag_key: "f" + key.slice(1), owner: "Marcus", scope: "rostered",
  note: null, news: null, drafted_at: "2026-12-11T00:20:00-08:00", valid_until: until3(), ...over });

test("flag cards on the real page and Worker: one Save per choice (moves off)", { timeout: 120000 }, async () => {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
    .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
  await runner("/snapshot", { schema: 1, built_at: "x", run: { id: "r", label: "the 12:05 AM run" }, ledger: { last_entry: 40 },
    league: { week: 7 }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } });
  page();
  globalThis.location = { hash: "#cards" };                              // the hub's "In your GM" link
  await import(new URL("public/app.js?id2", W));
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden, "the chat view", 20000);
  const pushed = await runner("/injury_drafts", { manager: "Marcus", built_at: "2026-12-11T00:20:00-08:00", drafts: [
    flagCard("00000000000a", { flag_kind: "return-passed", subject: "injury", player: "Dana Guard", title: "Return date passed",
      why: "Return date 12-10 passed; Yahoo still has him O.",
      news: { status: "no-date", return_text: "No new date in the news", reason: "Day-to-day, no timetable.", quote: null,
        sources: [{ title: "U", outlet: "ESPN", date: "2026-12-10", url: ESPN }], confidence: "medium", date: null },
      choices: [{ label: "Push to his next game (Sat 12-12)", line: "Injury: Dana Guard back 12/12" },
        { label: "Remove the entry", line: "Injury remove: Dana Guard" }, { label: "Keep it as is", keep: true }] }),
    flagCard("00000000000b", { flag_kind: "return-passed", subject: "injury", player: "Jordan Wing", scope: "not rostered",
      owner: null, title: "Return date passed", why: "Return date 12-10 passed; his Yahoo tag is unknown.",
      note: "His entry affects nothing now (not on a roster). He played Thu 12-10 (box score).",
      choices: [{ label: "Remove it", line: "Injury remove: Jordan Wing" }, { label: "Keep it", keep: true }] }),
    flagCard("00000000000c", { flag_kind: "rest-flag", subject: "rest", player: "Alpha Player", title: "Rest pattern",
      why: "Sat 2 of his last 2 back-to-back second nights.",
      choices: [{ label: "Every second night", line: "Rest: Alpha Player b2b" }, { label: "Now and then", line: "Rest: Alpha Player 1 in 4" },
        { label: "Not a pattern: stop asking", line: "Rest: Alpha Player no entry" }] })] });
  assert.equal(pushed.stored, 3);
  await seenUntil(() => !$("drafts").hidden && dcards().length === 3, "the cards");
  assert.equal($("drafts").querySelector("summary").textContent, "Waiting for you · 3");
  assert.equal($("drafts").querySelector("details").open, true);
  const card = (p) => [...dcards()].find((c) => c.textContent.includes(p));
  const rest = card("Alpha Player"), dana = card("Dana Guard"), jordan = card("Jordan Wing");
  assert.match(rest.textContent, /^Rest patternAlpha Player · MarcusSat 2 of his last 2 back-to-back second nights\./);
  assert.deepEqual(rest.querySelectorAll("button").map((x) => x.textContent), ["Every second nightRest: Alpha Player b2b",
    "Now and thenRest: Alpha Player 1 in 4", "Not a pattern: stop askingRest: Alpha Player no entry"]);
  assert.deepEqual(dana.querySelectorAll("button").map((x) => x.textContent), ["Push to his next game (Sat 12-12)Injury: Dana Guard back 12/12",
    "Remove the entryInjury remove: Dana Guard", "Keep it as is"]);
  assert.match(dana.textContent, /No new date in the newsDay-to-day, no timetable\./);
  assert.equal(dana.querySelector("a").href, ESPN);
  assert.match(jordan.textContent, /His entry affects nothing now \(not on a roster\)\. He played Thu 12-10 \(box score\)\./);
  assert.deepEqual(jordan.querySelectorAll("button").map((x) => x.textContent), ["Remove itInjury remove: Jordan Wing", "Keep it"]);
  assert.equal(github.length, 0);
  ok("the hub's link opens the line; each card: the flag's words and one button per choice with its exact line");

  // -- Save "Every second night": the receipt carries the STORED line; entry.yml with the id only
  rest.querySelectorAll("button")[0].click();
  const id = (k) => env.DB.raw.prepare("SELECT id FROM moves WHERE json_extract(check_json, '$.key') = ?").get(k).id;
  await until(() => github.length === 1 && /^Saving/.test(card("Alpha Player").textContent), "Saving");
  assert.deepEqual(github[0].inputs, { move: id("00000000000c") });
  assert.match(card("Alpha Player").textContent, /Rest: Alpha Player b2b/);
  const job = await runner(`/move_job/${id("00000000000c")}`);
  assert.deepEqual([job.text, job.card, job.key], ["Rest: Alpha Player b2b", "flag", "00000000000c"]);
  await runner("/move_applied", { move: id("00000000000c"), verdict: "applied" });
  const code = env.DB.raw.prepare("SELECT code FROM moves WHERE id = ?").get(id("00000000000c")).code;
  await seenUntil(() => card("Alpha Player").textContent.includes(`Saved: Rest: Alpha Player b2b (GM #${code}).`), "Saved");
  ok(`the choice's Save: "Saved: Rest: Alpha Player b2b (GM #${code})."`);

  // -- Keep it (the inert one)
  card("Jordan Wing").querySelectorAll("button")[1].click();
  await until(() => github.length === 2 && /^Saving/.test(card("Jordan Wing").textContent), "Saving the Keep");
  const kj = await runner(`/move_job/${id("00000000000b")}`);
  assert.equal(kj.text, "Keep as is: Jordan Wing");
  await runner("/move_applied", { move: id("00000000000b"), verdict: "applied" });
  const kc = env.DB.raw.prepare("SELECT code FROM moves WHERE id = ?").get(id("00000000000b")).code;
  await seenUntil(() => card("Jordan Wing").textContent.includes(`Kept as is (GM #${kc}).`), "Kept");
  assert.equal($("drafts").querySelector("summary").textContent, "Waiting for you · 1");
  ok(`Keep: "Kept as is (GM #${kc})."; the line counts the one still waiting`);

  // -- the next night the engine closes the last one (his entry was changed at his desk): "No longer needed"
  await runner("/injury_drafts", { manager: "Marcus", built_at: "x", drafts: [],
    closed: [{ key: "00000000000a", why: "No longer needed: his entry was changed." }] });
  await seenUntil(() => /^ClosedDana Guard/.test(card("Dana Guard").textContent), "Closed");
  assert.match(card("Dana Guard").textContent, /No longer needed: his entry was changed\./);
  assert.equal(card("Dana Guard").querySelectorAll("button").length, 0);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n, 0);       // nothing went into a chat
  ok("closed by the engine: \"No longer needed: ...\", no buttons; nothing stored in a chat");
});
