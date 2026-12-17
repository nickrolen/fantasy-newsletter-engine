// AF3's click-through, without a browser (GP1's harness: test/fake_dom.js): the real page (public/app.js) against the real
// Worker, moves OFF. The morning's cards: a removal ("Remove entry"), an entry-check ("Keep entry as is") and the line
// over them, whose count falls as he taps, with no reload: "2 waiting for you" ... "Injury file up to date as of ...".
// Then a red line, with names; and a line with no cards at all.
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

const sum = (key, over = {}) => ({ card: "summary", key, head: "Injury file: 21 entries · 25 checked on schedule", tail: "0 missed", red: [],
  clear: "Injury file up to date as of Thu 12-17, 12:14 AM Pacific", note: null, stale: "The injury file hasn't been checked since Thu 12-17, 12:14 AM Pacific.",
  built_at: new Date().toISOString(), valid_until: until3(), ...over });
const push = (...drafts) => runner("/injury_drafts", { manager: "Marcus", built_at: "x", drafts });

test("the morning's cards settle in one tap each and the line counts down (moves off)", { timeout: 120000 }, async () => {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
    .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
  await runner("/snapshot", { schema: 1, built_at: "x", run: { id: "r", label: "the 12:05 AM run" }, ledger: { last_entry: 40 },
    league: { week: 8 }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } });
  page();
  await import(new URL("public/app.js?af3", W));
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden, "the chat view", 20000);
  assert.ok($("drafts").hidden);
  const line = () => ($("drafts").querySelector("div.dfile")?.querySelectorAll("p") || []).map((x) => [x.className, x.textContent]);
  const card = (p) => [...dcards()].find((c) => c.textContent.includes(p));
  const id = (k) => env.DB.raw.prepare("SELECT id FROM moves WHERE json_extract(check_json, '$.key') = ?").get(k).id;

  // -- the line alone, with no card
  await push(sum("0000000000a0"));
  await seenUntil(() => !$("drafts").hidden, "the line");
  assert.deepEqual(line(), [["ph", "Injury file up to date as of Thu 12-17, 12:14 AM Pacific"]]);
  assert.equal($("drafts").querySelector("details"), null);
  ok("no cards: the line alone");

  await push({ key: "00000000000a", player: "Alpha Player", scope: "rostered", owner: "Marcus", draft_kind: "update", trigger: "Yahoo has him healthy",
    line: "Injury remove: Alpha Player", saveable: true, why_not: null, injury: null, return_text: 'He\'s back: "returned from a 23-game absence". Remove his entry?',
    quote: null, reason: "He played Wednesday.", sources: [{ title: "U", outlet: "ESPN", date: "2026-12-16", url: ESPN }], confidence: "high",
    drafted_at: "2026-12-17T00:14:00-08:00", valid_until: until3() },
  flagCard("00000000000b", { flag_kind: "entry-check", subject: "injury", player: "Beta Player", title: "Check his entry",
    why: "Yahoo has him healthy but his entry keeps him out until 12-20.", note: "His entry: back Sun 12-20.",
    choices: [{ label: "Keep entry as is", keep: true }, { label: "Remove entry", line: "Injury remove: Beta Player" }] }));
  await push(sum("0000000000a1"));
  await seenUntil(() => dcards().length === 2, "the cards");
  assert.deepEqual(line(), [["ph", "Injury file: 21 entries · 25 checked on schedule · 2 waiting for you · 0 missed"]]);
  assert.equal($("drafts").querySelector("summary").textContent, "Waiting for you · 2");
  const a = card("Alpha Player");
  assert.match(a.textContent, /^Remove his injury entry\?Alpha Player · MarcusInjury remove: Alpha PlayerHe's back: "returned from a 23-game absence"\. Remove his entry\?/);
  assert.deepEqual(a.querySelectorAll("button").map((x) => x.textContent), ["Cancel", "Remove entry"]);

  // -- Remove entry: one tap
  a.querySelectorAll("button")[1].click();
  await until(() => /^Removing/.test(card("Alpha Player").textContent), "Removing");
  assert.match(line()[0][1], /1 waiting for you · 1 saving · 0 missed$/);
  assert.equal((await runner(`/move_job/${id("00000000000a")}`)).text, "Injury remove: Alpha Player");
  await runner("/move_applied", { move: id("00000000000a"), verdict: "applied" });
  await seenUntil(() => /Removed Alpha Player's injury entry \(GM #/.test(card("Alpha Player").textContent), "Removed");

  // -- Keep entry as is: one tap; then the sentence he relies on
  card("Beta Player").querySelectorAll("button")[0].click();
  await until(() => /^Saving/.test(card("Beta Player").textContent), "Saving the Keep");
  assert.notEqual(line()[0][1], "Injury file up to date as of Thu 12-17, 12:14 AM Pacific");     // not before it's in
  await runner("/move_applied", { move: id("00000000000b"), verdict: "applied" });
  await seenUntil(() => /Kept as is \(GM #/.test(card("Beta Player").textContent), "Kept");
  assert.deepEqual(line(), [["ph", "Injury file up to date as of Thu 12-17, 12:14 AM Pacific"]]);
  ok("Remove entry, Keep entry as is: the line counts down to \"up to date\" with no reload");

  // -- a night something was missed: red, with names
  await push(sum("0000000000a2", { tail: "2 missed", red: ["2 missed (the monthly cap is reached): Delta Player, Gamma Player."], note: "Not re-checked: Omega Player." }));
  await seenUntil(() => line().length === 3, "the red line");
  assert.deepEqual(line(), [["perr", "Injury file: 21 entries · 25 checked on schedule · 0 waiting for you · 2 missed"],
    ["perr", "2 missed (the monthly cap is reached): Delta Player, Gamma Player."], ["psm", "Not re-checked: Omega Player."]]);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n, 0);
  ok("a miss: red, named");
});
