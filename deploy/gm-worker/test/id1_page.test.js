// ID1's click-through, without a browser (GP1's harness: test/fake_dom.js): the real chat page (public/app.js) against the
// real Worker (src/index.js), moves OFF (drafts are live whatever MOVES_LIVE says). Made-up league; Marcus is the
// commissioner. The nightly pushes two drafts; his page shows one line at the top ("Drafted injury entries · 2 waiting")
// that opens into the cards: the saveable one with its line, when he's back, the reason, the source as a link and
// Cancel / Save; the other with why there's nothing to save and Dismiss. Save: the receipt and entry.yml's dispatch (the
// id only); "Saving"; the apply's callback; "Saved (GM #…)". Dismiss: "Dismissed". Nothing goes into a chat.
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

test("drafted injury entries on the real page and Worker (moves off)", { timeout: 120000 }, async () => {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, 'Marcus', 'now', ?)")
    .run(await sha256(normInvite("K7Q2-M9XA-3PD8")), Math.floor(Date.now() / 1000) + 3600);
  await runner("/snapshot", { schema: 1, built_at: "x", run: { id: "r", label: "the 12:05 AM run" }, ledger: { last_entry: 40 },
    league: { week: 7 }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } });
  page();
  await import(new URL("public/app.js?id1", W));
  await until(() => !$("v-setup").hidden, "the setup view");
  $("code").value = "K7Q2-M9XA-3PD8"; $("p1").value = $("p2").value = "correct horse battery staple";
  $("setupForm").dispatch("submit");
  await until(() => !$("v-chat").hidden, "the chat view", 20000);
  assert.ok($("drafts").hidden);
  ok("no drafts: no line");

  // -- the nightly pushes two drafts; his page shows the line, which opens into the cards
  const pushed = await runner("/injury_drafts", { manager: "Marcus", built_at: "2026-12-09T00:20:00-08:00", drafts: [
    { key: "00000000000a", player: "Alpha Player", scope: "rostered", owner: "Marcus", draft_kind: "new", trigger: "O, no entry",
      line: "Injury: Alpha Player left hamstring strain, back 12/20", saveable: true, why_not: null, injury: "left hamstring strain",
      return_text: "Back Sun 12-20", quote: "expected to return Dec. 20", reason: "The team said he'll be back after the break.",
      sources: [{ title: "Update", outlet: "ESPN", date: "2026-12-08", url: ESPN }], confidence: "high",
      drafted_at: "2026-12-09T00:20:00-08:00", valid_until: until3() },
    { key: "00000000000b", player: "Beta Player", scope: "free agent", owner: null, draft_kind: "new", trigger: "O, no entry",
      line: null, saveable: false, why_not: "No return date in the news yet: nothing to save.", injury: null,
      return_text: "No return date in the news", quote: null, reason: "Day-to-day.", sources: [], confidence: "low",
      drafted_at: "2026-12-09T00:20:00-08:00", valid_until: until3() }] });
  assert.equal(pushed.stored, 2);
  await seenUntil(() => !$("drafts").hidden && dcards().length === 2, "the drafts line");
  assert.equal($("drafts").querySelector("summary").textContent, "Drafted injury entries · 2 waiting");
  const [b, a] = dcards();                                              // newest first; pushed together: by id
  const save = [a, b].find((c) => /Alpha Player/.test(c.textContent)), info = [a, b].find((c) => /Beta Player/.test(c.textContent));
  assert.match(save.textContent, /^Save this injury entry\?Alpha Player · MarcusInjury: Alpha Player left hamstring strain, back 12\/20Back Sun 12-20/);
  assert.deepEqual(save.querySelectorAll("button").map((x) => x.textContent), ["Cancel", "Save"]);
  const link = save.querySelector("a");
  assert.deepEqual([link.href, link.target, link.rel, link.textContent], [ESPN, "_blank", "noopener noreferrer", "ESPN · 12-08"]);
  assert.match(info.textContent, /^Nothing to saveBeta Player · free agent/);
  assert.match(info.textContent, /No return date in the news yet: nothing to save\./);
  assert.deepEqual(info.querySelectorAll("button").map((x) => x.textContent), ["Dismiss"]);
  assert.equal(github.length, 0);
  ok("the line opens into the cards: the entry, when, why, the source as a link, Cancel / Save; Dismiss on the other");

  // -- Save: the receipt; entry.yml with the id only; Saving
  save.querySelectorAll("button")[1].click();
  const id = env.DB.raw.prepare("SELECT id FROM moves WHERE kind = 'injury' AND json_extract(check_json, '$.key') = '00000000000a'").get().id;
  await until(() => github.length === 1 && [...dcards()].some((c) => /^Saving/.test(c.textContent)), "Saving");
  assert.match(github[0].url, /workflows\/entry\.yml\/dispatches$/); assert.deepEqual(github[0].inputs, { move: id });
  const code = env.DB.raw.prepare("SELECT code FROM moves WHERE id = ?").get(id).code;
  ok(`Save: receipt GM #${code}; entry.yml with the id only; the card says Saving`);

  // -- the run applies it and calls back: Saved
  const job = await runner(`/move_job/${id}`);
  assert.deepEqual([job.purpose, job.kind, job.text], ["apply", "injury", "Injury: Alpha Player left hamstring strain, back 12/20"]);
  await runner("/move_applied", { move: id, verdict: "applied" });
  await seenUntil(() => [...dcards()].some((c) => c.textContent.includes(`Saved (GM #${code}).`)), "Saved");
  ok(`the callback: "Saved (GM #${code})."`);

  // -- Dismiss the other
  const inf = [...dcards()].find((c) => /Beta Player/.test(c.textContent));
  inf.querySelectorAll("button")[0].click();
  await until(() => [...dcards()].some((c) => /^DismissedBeta Player/.test(c.textContent)), "Dismissed");
  assert.equal(env.DB.raw.prepare("SELECT state FROM moves WHERE json_extract(check_json, '$.key') = '00000000000b'").get().state, "cancelled");
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n, 0);       // nothing went into a chat
  ok("Dismiss: cancelled on the Worker; nothing stored in a chat");
});
