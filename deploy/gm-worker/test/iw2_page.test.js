// IW2's click-through, without a browser (GP1's harness: test/fake_dom.js; ID2's page test): the real chat page
// (public/app.js) against the real Worker (src/index.js), moves OFF. Made-up league; Marcus is the commissioner. The
// nightly pushes a mid-week IL card and a rest card for the same player, and the summary line: the line counts the IL
// change first, in red; the card shows its lines and two buttons; "Keep it open" sends nothing ("Left open"); "Benched"
// is Keep's receipt ("Keep as is: Ned Hale") and reads "Marked: Benched, Marcus told (GM #...)"; a new start's card comes
// back and supersedes nothing else.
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

const summary = () => ({ card: "summary", key: "5555555555a5", head: "Injury file: 4 entries \u00b7 4 checked on schedule",
  tail: "0 missed", red: [], clear: "Injury file up to date as of Sat 02-02, 12:20 AM Pacific",
  stale: "The injury file hasn't been checked since Sat 02-02, 12:20 AM Pacific.", note: null,
  built_at: new Date().toISOString(), valid_until: until3() });
const ilCard = (key, over = {}) => flagCard(key, { flag_kind: "il-midweek", subject: "il", player: "Ned Hale", owner: "Marcus",
  title: "Mid-week IL change", why: "Marcus took Ned Hale off IL.",
  note: "Bench him in Yahoo: Commissioner Tools \u203a Manage Other Teams \u203a Edit Rosters \u203a Edit Roster for Marcus's team, BN each day through Sun 02-03.",
  lines: [{ text: "Thu 01-31 \u00b7 week 3 \u00b7 not a window day", hot: false },
    { text: "Ned Hale up from IL \u00b7 Ike Moss to IL", hot: false },
    { text: "Started anyway: Thu 01-31 (UTIL).", hot: true }],
  choices: [{ label: "Benched, Marcus told", keep: true }, { label: "Keep it open", open: true }], ...over });

test("an IL card on the real page and Worker: the line counts it first; Keep it open sends nothing; Benched is a Keep", { timeout: 120000 }, async () => {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
    .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
  await runner("/snapshot", { schema: 1, built_at: "x", run: { id: "r", label: "the 12:05 AM run" }, ledger: { last_entry: 40 },
    league: { week: 7 }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } });
  page();
  globalThis.location = { hash: "#cards" };
  await import(new URL("public/app.js?iw2", W));
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden, "the chat view", 20000);
  const rest = flagCard("00000000000c", { flag_kind: "rest-flag", subject: "rest", player: "Ned Hale", title: "Rest pattern",
    why: "Sat 2 of his last 2 back-to-back second nights.",
    choices: [{ label: "Every second night", line: "Rest: Ned Hale b2b" }, { label: "Keep it as is", keep: true }] });
  const pushed = await runner("/injury_drafts", { manager: "Marcus", built_at: "2030-02-02T00:20:00-08:00",
    drafts: [ilCard("00000000000a"), rest] });
  assert.equal(pushed.stored, 2);
  await runner("/injury_drafts", { manager: "Marcus", built_at: "2030-02-02T00:20:00-08:00", drafts: [summary()] });
  await seenUntil(() => !$("drafts").hidden && dcards().length === 2, "the cards");
  const line = $("drafts").querySelector("div.dfile");
  const ps = line.querySelectorAll("p");
  assert.deepEqual([ps[0].className, ps[0].textContent], ["perr", "1 mid-week IL change"]);            // first, in red
  assert.match(ps[1].textContent, /2 waiting for you/);
  const card = (h) => [...dcards()].find((c) => c.textContent.startsWith(h));
  const c = card("Mid-week IL change");
  assert.match(c.textContent, /^Mid-week IL changeNed Hale · MarcusMarcus took Ned Hale off IL\.Thu 01-31 · week 3 · not a window day/);
  assert.ok(c.querySelectorAll("p").some((p) => p.className === "perr" && p.textContent === "Started anyway: Thu 01-31 (UTIL)."));
  assert.match(c.textContent, /Bench him in Yahoo: Commissioner Tools › Manage Other Teams › Edit Rosters › Edit Roster for Marcus/);
  assert.deepEqual(c.querySelectorAll("button").map((x) => x.textContent), ["Benched, Marcus told", "Keep it open"]);
  assert.ok(card("Rest pattern"), "an IL card never replaces his rest card (its own subject)");
  ok("the line counts the IL change first, in red; the card shows its lines and its two buttons");

  // -- Keep it open: nothing is sent; the card says so and waits
  c.querySelectorAll("button")[1].click();
  await until(() => card("Mid-week IL change").textContent.includes("Left open: it stays here"), "Left open");
  assert.equal(github.length, 0);
  assert.equal(env.DB.raw.prepare("SELECT state FROM moves WHERE json_extract(check_json, '$.key') = '00000000000a'").get().state, "checked");
  ok("Keep it open: nothing sent, the card waits (Left open)");

  // -- Benched: Keep's receipt; applied -> "Marked: Benched, Marcus told"
  card("Mid-week IL change").querySelectorAll("button")[0].click();
  const id = env.DB.raw.prepare("SELECT id FROM moves WHERE json_extract(check_json, '$.key') = '00000000000a'").get().id;
  await until(() => github.length === 1 && /^Saving/.test(card("Saving")?.textContent || ""), "Saving");
  const job = await runner(`/move_job/${id}`);
  assert.deepEqual([job.text, job.card, job.key], ["Keep as is: Ned Hale", "flag", "00000000000a"]);
  await runner("/move_applied", { move: id, verdict: "applied" });
  const code = env.DB.raw.prepare("SELECT code FROM moves WHERE id = ?").get(id).code;
  await seenUntil(() => card("Marked")?.textContent.includes(`Marked: Benched, Marcus told (GM #${code}).`), "Marked");
  ok(`Benched: "Marked: Benched, Marcus told (GM #${code})."`);

  // -- he starts again: the nightly's new card for the same change supersedes nothing but an open IL card of his
  const again = await runner("/injury_drafts", { manager: "Marcus", built_at: "2030-02-03T00:20:00-08:00",
    drafts: [ilCard("00000000000b", { lines: [{ text: "Started again: Sat 02-02 (UTIL) (you marked him benched Fri 02-01).", hot: true }] })] });
  assert.deepEqual([again.stored, again.superseded], [1, 0]);
  await seenUntil(() => [...dcards()].some((x) => x.textContent.includes("Started again: Sat 02-02")), "back");
  ok("a new start: the card is back");

  // -- the night after the window: the engine closes it (and the rest flag clears): no button left, no poll left
  await runner("/injury_drafts", { manager: "Marcus", built_at: "2030-02-05T00:20:00-08:00", drafts: [], closed: [
    { key: "00000000000b", why: "No longer needed: the next window has passed." },
    { key: "00000000000c", why: "No longer needed: the data no longer flags a pattern." }] });
  await seenUntil(() => [...dcards()].some((x) => x.textContent.includes("No longer needed: the next window has passed.")), "closed");
  assert.equal([...dcards()].reduce((n, x) => n + x.querySelectorAll("button").length, 0), 0);
  ok("closed the night after the window: \"No longer needed: the next window has passed.\"");
});
