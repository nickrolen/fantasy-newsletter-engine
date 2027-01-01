// GM6 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md): a plan that stopped working (private per manager, out of the
// shared prompt), the GM's news search (what leaves the Worker, trust, dates, the limit, the cost), the offers chip, and
// T2's whole two-sided path with both managers on the list and with one off it. The harness is t2.test.js's: a made-up
// league (Marcus, Tyler, Dana, Jordan), GitHub and Anthropic faked. No live call.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, leagueDay, cost, buildRequest, WEB_SEARCH_USD } from "../src/index.js";
import { takeRecheck, nextStored, rowsFor, recheckText } from "../src/recheck.js";
import { newsRequest, newsRules, readNews, sourceTime, trustedHost, MAX_NEWS, NEWS_DEF } from "../src/news.js";
import { GENERAL } from "../src/prompt.js";
import { pacificDay, TRADES_RULES } from "../src/offers.js";
import { normMoves, whenLabel } from "../src/pricing.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { offersChip } from "../public/offers.js";
import { planCardView } from "../public/plans.js";
import { moveParts, resultCard } from "../public/pricing.js";

const rd = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const SCHEMA = rd("../schema.sql"), CASES = JSON.parse(rd("gm6_news_cases.json"));
const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (day, n) => { const d = new Date(`${day}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const TODAY = pacificDay(Date.now());
const MON0 = (() => { let d = TODAY; while (new Date(`${d}T12:00:00Z`).getUTCDay() !== 1) d = addDays(d, -1); return d; })();
const WEEKS = Object.fromEntries([0, 1, 2, 3, 4].map((i) => [String(8 + i), [addDays(MON0, 7 * i), addDays(MON0, 7 * i + 6)]]));

const PLAN = { entry: 7, text: "Marcus move: IL+Zed Sentinelle IL-Leo Vance", window: "2026-12-28", day: "Mon 12-28",
  head: "Your plan for Mon 12-28 no longer works", why: "Zed Sentinelle is healthy, so he can't go into an IL slot.", reason: "rule 2",
  alternatives: [{ label: "Activate Leo Vance, drop Zed Sentinelle", entry: "Marcus move: IL-Leo Vance -Zed Sentinelle",
    price: "Marcus: IL-Leo Vance -Zed Sentinelle; without entry 7", when: "Mon 12-28 window" }] };
const recheck = (rows = [PLAN]) => ({ as_of: "2026-12-22T00:10:00-08:00", by_manager: { Marcus: rows, Tyler: [], Dana: [], Jordan: [] } });
const NEWS_RULES = { trusted_domains: CASES.domains, fresh_hours: 36 };
const snapOf = (over = {}) => ({ schema: 1, built_at: new Date(Date.now() - 3600e3).toISOString(), run: { id: "r1", label: "the 6:04 AM run" },
  league: { week: 8, move: { kind: "chat", effective: addDays(MON0, 7), budget_week: 8, weeks: [9, 10] }, weeks: WEEKS, trade_deadline: addDays(TODAY, 80) },
  player_news: NEWS_RULES, missing: {},
  teams: { Marcus: { roster: { players: [{ player: "Leo Vance", tag: "O", return_date: "2027-01-04", nba_team: "ORL" }] } }, Tyler: {}, Dana: {}, Jordan: {} },
  ...over });

function d1() {
  const db = new DatabaseSync(":memory:"); db.exec(SCHEMA);
  const stmt = (sql, args = []) => ({ bind: (...a) => stmt(sql, a), first: async () => db.prepare(sql).get(...args) ?? null,
    all: async () => ({ results: db.prepare(sql).all(...args) }), run: async () => { db.prepare(sql).run(...args); return { success: true }; },
    _run: () => db.prepare(sql).run(...args) });
  return { raw: db, prepare: (s) => stmt(s), batch: async (ss) => { db.exec("BEGIN"); try { for (const s of ss) s._run(); db.exec("COMMIT"); } catch (e) { db.exec("ROLLBACK"); throw e; } return []; } };
}
function kv() {
  const m = new Map();
  return { m, put: async (k, v, o = {}) => m.set(k, { v, meta: o.metadata ?? null }), get: async (k) => m.get(k)?.v ?? null,
    getWithMetadata: async (k) => ({ value: m.get(k)?.v ?? null, metadata: m.get(k)?.meta ?? null }) };
}
let env, waits, logs, keepConsole;
const ctx = { waitUntil: (p) => waits.push(p) };
beforeEach(() => {
  env = { DB: d1(), KV: kv(), MANAGERS: MGRS.join(","), MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40", DAILY_PRICINGS: "3",
    ANTHROPIC_API_KEY: "sk-test", UPLOAD_TOKEN: "up", GITHUB_DISPATCH_TOKEN: "gh", TRADES_LIVE: "false" };
  waits = []; logs = [];
  keepConsole = { log: console.log, error: console.error };
  for (const k of Object.keys(keepConsole)) console[k] = (...a) => { logs.push(a.map(String).join(" ")); };
});
afterEach(() => { Object.assign(console, keepConsole); });

async function call(path, body, { origin = "https://gm.test", auth = null, method = "POST" } = {}) {
  const h = { "Content-Type": "application/json", "CF-Connecting-IP": "198.51.100.7", ...(auth ? { Authorization: auth } : {}) };
  if (origin) h.Origin = origin;
  const text = method === "GET" ? undefined : JSON.stringify(body);
  if (text !== undefined) h["Content-Length"] = String(Buffer.byteLength(text));
  return worker.fetch(new Request(`https://gm.test${path}`, { method, headers: h, body: text }), env, ctx);
}
const J = async (r) => [r.status, await r.json()];
const RUN = { origin: null, auth: "Bearer up" };
const putSnap = async (s = snapOf()) => { const [st, b] = await J(await call("/snapshot", s, RUN)); assert.equal(st, 200, JSON.stringify(b)); };
const TOK = {};
async function signUp(m) {
  const code = `${m.toUpperCase().padEnd(4, "X").slice(0, 4)}-M9XA-3PD8`;
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, 'now', ?)")
    .run(await sha256(normInvite(code)), m, Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  TOK[m] = (await deriveKeys("correct horse battery " + m, salt, 1000)).token;
  assert.equal((await J(await call("/claim", { manager: m, invite: code, salt, verifier: TOK[m] })))[0], 200);
}
const as = (m, b = {}) => ({ manager: m, token: TOK[m], ...b });
const CHAT = "AAAAAAAAAAAAAAAAAAAAAA";

const start = { type: "message_start", message: { usage: { input_tokens: 100, output_tokens: 1 } } };
const txt = (t) => [{ type: "content_block_start", index: 0, content_block: { type: "text", text: "" } }, { type: "content_block_delta", index: 0, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: 0 }];
const tool = (i, id, name, input) => [{ type: "content_block_start", index: i, content_block: { type: "tool_use", id, name, input: {} } }, { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input) } }, { type: "content_block_stop", index: i }];
const end = (r) => [{ type: "message_delta", delta: { stop_reason: r }, usage: { output_tokens: 10 } }];
const sse = (evs) => new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(evs.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join(""))); c.close(); } });
// chat rounds stream; a news call (no "stream") gets newsReply
const iso0 = (ms) => new Date(ms).toISOString();
const reply = (o = {}) => ({ content: [{ type: "server_tool_use", id: "s", name: "web_search", input: { query: "q" } },
  { type: "web_search_tool_result", tool_use_id: "s", content: [{ type: "web_search_result", url: "https://www.espn.com/nba/1", title: "t", page_age: "5 hours ago" },
    { type: "web_search_result", url: "https://statz.ai/2", title: "t2", page_age: null }] },
  { type: "text", text: JSON.stringify({ report: { says: "Vance is expected back in two weeks.", outlet: "ESPN", url: "https://www.espn.com/nba/1",
    date: pacificDay(Date.now() - 5 * 3600e3), published: null, ...o } }) }],
  usage: { input_tokens: 9000, output_tokens: 400, server_tool_use: { web_search_requests: 1 } } });
function net({ rounds = [], news = [reply()], github = 204 } = {}) {
  const seen = { chat: [], news: [], github: [] };
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith("https://api.github.com/")) { seen.github.push(JSON.parse(init.body)); return new Response(null, { status: github }); }
    const b = JSON.parse(init.body);
    if (!b.stream) { seen.news.push(b); const x = news[Math.min(seen.news.length, news.length) - 1]; return x instanceof Response ? x : new Response(JSON.stringify(x), { status: 200 }); }
    seen.chat.push(b);
    return new Response(sse(rounds.shift() || [start, ...txt("OK."), ...end("end_turn")]), { status: 200 });
  };
  return seen;
}
async function ask(m, message, seen) {
  const r = await call("/chat", as(m, { message, chat_id: CHAT }));
  assert.equal(r.status, 200);
  const out = await r.text();
  await Promise.all(waits);
  return { out, last: seen.chat.at(-1), usage: env.DB.raw.prepare("SELECT * FROM usage WHERE manager = ? AND day = ?").get(m, leagueDay()) };
}
const results = (req) => req.messages.at(-1).content.map((b) => b.content);

// ================================================================== s.1 a plan that stopped working

test("the re-check leaves the snapshot: nothing private in the shared prefix, and only he gets his rows", async () => {
  for (const m of MGRS) await signUp(m);
  const s = snapOf({ ledger_recheck: recheck() });
  await putSnap(s);
  assert.ok(!(await env.KV.get("snapshot")).includes("Sentinelle") && !(await env.KV.get("snapshot")).includes("ledger_recheck"));
  const seen = net();
  for (const m of MGRS) {
    const [st, b] = await J(await call("/move_status", as(m)));
    assert.equal(st, 200);
    const a = await ask(m, "Anything new?", seen);
    const [rules, snap, mine] = a.last.system.map((x) => x.text);
    assert.ok(!(rules + snap).includes("Sentinelle"), m);
    if (m === "Marcus") {
      assert.equal(b.plans.length, 1);
      assert.match(mine, /Your plan for Mon 12-28 no longer works: Zed Sentinelle is healthy/);
      assert.match(mine, /A new plan replaces it on its own/);
    } else {
      assert.equal(b.plans, undefined);
      assert.ok(!JSON.stringify(b).includes("Sentinelle") && !JSON.stringify(a.last).includes("Sentinelle"), m);
    }
  }
  assert.ok(!logs.join("\n").includes("Sentinelle"));
  // his rows need his token
  assert.equal((await call("/move_status", { manager: "Marcus", token: TOK.Tyler })).status, 401);
  assert.equal((await call("/move_status", { manager: "Marcus" })).status, 401);
});

test("it goes when the next run has none; a run that couldn't re-check keeps it, marked, and its error stays private", async () => {
  await signUp("Marcus");
  await putSnap(snapOf({ ledger_recheck: recheck() }));
  await putSnap(snapOf({ missing: { ledger_recheck: "KeyError: Zed Sentinelle", stakes: "x" } }));
  let [, b] = await J(await call("/move_status", as("Marcus")));
  assert.equal(b.plans[0].stale, true);
  assert.match(planCardView(b.plans[0]).stale, /^Not checked again since Tue.*12:10 AM\.$/);
  const snap = await env.KV.get("snapshot");
  assert.ok(!snap.includes("Sentinelle") && snap.includes('"stakes"'));
  await putSnap(snapOf({ ledger_recheck: recheck([]) }));                 // it holds again, or was voided
  [, b] = await J(await call("/move_status", as("Marcus")));
  assert.equal(b.plans, undefined);
  await putSnap(snapOf({ ledger_recheck: recheck() }));
  await putSnap(snapOf());                                                // an engine without the part
  [, b] = await J(await call("/move_status", as("Marcus")));
  assert.equal(b.plans, undefined);
});

test("the pure parts: a malformed part shows nothing; an odd manager name finds nobody's", () => {
  assert.equal(takeRecheck({ ledger_recheck: "x" }).value, null);
  assert.equal(nextStored({ value: null, failed: true }, null), null);
  assert.deepEqual(rowsFor(null, "Marcus"), []);
  assert.deepEqual(rowsFor(recheck(), "__proto__"), []);
  assert.deepEqual(rowsFor({ by_manager: { Marcus: [{ entry: "7", head: "h", why: "w" }, null] } }, "Marcus"), []);
  assert.equal(recheckText(recheck(), "Tyler"), "");
  const v = planCardView(rowsFor(recheck(), "Marcus")[0]);
  assert.equal(v.text, "Your plan for Mon 12-28 no longer works: Zed Sentinelle is healthy, so he can't go into an IL slot.");
  assert.deepEqual(v.prices, [{ label: "Price: Activate Leo Vance, drop Zed Sentinelle", moves: PLAN.alternatives[0].price, when: "Mon 12-28 window" }]);
});

test("its Price is one the Worker takes, for him only, and the cards read plainly", async () => {
  const t = PLAN.alternatives[0].price;
  assert.equal(normMoves(MGRS, "Marcus", t), t);
  assert.throws(() => normMoves(MGRS, "Tyler", t), /only Tyler's own moves/);
  assert.equal(whenLabel(snapOf(), t).endsWith(" window"), true);
  assert.deepEqual(moveParts(t).map((x) => x.t), ["IL− Leo Vance", "− Zed Sentinelle", ";", "in place of your old plan"]);
  const c = resultCard({ result: { horizon: { kind: "chat" }, steps: [{ kind: "activate", activate: "Leo Vance", drop: "Zed Sentinelle", joins: "2026-12-28",
    drop_keep: 0.123, weeks: [] }], total: { weeks: [] } } }, t);
  assert.match(c.sub, /^Mon 12-28 window/);
  assert.deepEqual(c.rows, [["Leo Vance back from IL, Zed Sentinelle dropped", "Mon 12-28", "", ""], ["Zed Sentinelle's keep chance", "", "12.3%", ""]]);
  await signUp("Marcus"); await putSnap();
  const seen = net();
  const [st, b] = await J(await call("/price", as("Marcus", { chat_id: CHAT, moves: t })));
  assert.equal(st, 200, JSON.stringify(b));
  assert.deepEqual(Object.keys(seen.github[0].inputs), ["job"]);
});

// ================================================================== s.2 the news

test("what leaves the Worker is a player's name and fixed words: no manager, plan, offer or question", async () => {
  await signUp("Marcus");
  await putSnap(snapOf({ ledger_recheck: recheck() }));
  const seen = net({ rounds: [[start, ...tool(0, "n1", "player_news", { player: "leo vance", about: "injury", note: "Marcus offers him to Dana" }), ...end("tool_use")]] });
  const a = await ask("Marcus", "SECRET-QUESTION: should I trade Vance to Dana?", seen);
  assert.equal(seen.news.length, 1);
  const q = seen.news[0], body = JSON.stringify(q);
  for (const w of [...MGRS, "SECRET", "trade", "offer", "Sentinelle", "snapshot", "plan"]) assert.ok(!body.includes(w), w);
  assert.equal(q.messages.length, 1);
  assert.match(q.messages[0].content, /^Player: Leo Vance \(ORL\)$/m);
  assert.match(q.messages[0].content, /^Search for exactly: Leo Vance injury [A-Z][a-z]+ \d{1,2}$/m);
  assert.deepEqual(q.tools, [{ type: "web_search_20250305", name: "web_search", max_uses: 1 }]);
  assert.ok(q.messages[0].content.includes(CASES.domains.join(", ")));
  const got = JSON.parse(results(a.last)[0]);
  assert.equal(got.newest.outlet, "ESPN");
  assert.match(got.newest.date, /^\w{3} \d\d-\d\d$/);
  assert.equal(got.recent, true);
  assert.deepEqual(got.engine_has, { tag: "O", back: "2027-01-04" });
  assert.match(a.out, /Checking the news on Leo Vance/);
});

test("a name that isn't a player's is never searched, whatever it carries", async () => {
  await signUp("Marcus"); await putSnap();
  const bad = ["Dana's offer of Leo Vance to Marcus", "Dana", "", "Leo Vance injury Marcus wants to drop him"];
  for (const player of bad) {
    const seen = net({ rounds: [[start, ...tool(0, "n", "player_news", { player, about: "injury" }), ...end("tool_use")]] });
    const a = await ask("Marcus", "q", seen);
    assert.equal(seen.news.length, 0, player);
    assert.match(results(a.last)[0], /Not searched/);
  }
  const seen = net({ rounds: [[start, ...tool(0, "n", "player_news", { player: "Leo Vance", about: "Marcus's plan" }), ...end("tool_use")]] });
  await ask("Marcus", "q", seen);
  assert.equal(seen.news.length, 0);
});

test("two a message; the tokens and the searches are on his month", async () => {
  await signUp("Marcus"); await putSnap();
  const n = (i) => tool(i, `n${i}`, "player_news", { player: "Leo Vance", about: "injury" });
  const seen = net({ rounds: [[start, ...n(0), ...n(1), ...n(2), ...end("tool_use")]] });
  const a = await ask("Marcus", "q", seen);
  assert.equal(MAX_NEWS, 2);
  assert.equal(seen.news.length, 2);
  assert.match(results(a.last)[2], /News limit reached/);
  const want = cost("claude-sonnet-5-5", { input_tokens: 2 * 100 + 2 * 9000, output_tokens: 2 * 10 + 2 * 400, web_searches: 2 });
  assert.equal(a.usage.cost_usd, want);
  assert.ok(want > 2 * WEB_SEARCH_USD);
  assert.equal(a.usage.lookups, 0, "not one of his five lookups");
  env.MONTHLY_USD_PER_MANAGER = String(want / 2);                          // and the cap reads it
  assert.equal((await call("/chat", as("Marcus", { message: "again", chat_id: CHAT }))).status, 429);
});

test("the search failing, or no trusted list, is said and never a crash", async () => {
  await signUp("Marcus"); await putSnap();
  const r1 = () => [[start, ...tool(0, "n", "player_news", { player: "Leo Vance", about: "news" }), ...end("tool_use")]];
  let seen = net({ rounds: r1(), news: [new Response("{}", { status: 529 })] });
  let a = await ask("Marcus", "q", seen);
  assert.match(results(a.last)[0], /status 529.*say you couldn't check the news/);
  assert.ok(a.out.includes("event: done"));
  const s = snapOf(); delete s.player_news;
  await putSnap(s);
  seen = net({ rounds: r1() });
  a = await ask("Marcus", "q", seen);
  assert.equal(seen.news.length, 0);
  assert.match(results(a.last)[0], /isn't set up in this snapshot/);
  assert.equal(newsRules({ player_news: { trusted_domains: [], fresh_hours: 36 } }), null);
  assert.equal(newsRules({ player_news: { trusted_domains: ["a.com"] } }), null);
});

test("trust and dates: the injury drafter's cases", () => {
  for (const [u, want] of CASES.hosts) assert.equal(trustedHost(u, CASES.domains), want, u);
  for (const c of CASES.times) {
    const t = sourceTime(c, c.page_age, Date.parse(CASES.now));
    assert.equal(t, c.want ? Date.parse(c.want) : null, JSON.stringify(c));
  }
});

test("reading the answer: an unsearched, untrusted, undated or old source is said as what it is", () => {
  const rules = { domains: CASES.domains, freshHours: 36 }, now = Date.now();
  const R = (o, f = (x) => x) => readNews(f(reply(o)), rules, now);
  assert.equal(R({}).recent, true);
  assert.equal(R({ url: "https://www.espn.com/never-returned" }).newest, null);           // not a page the search gave
  assert.match(R({ url: "https://statz.ai/2" }).note, /Only statz\.ai had something/);
  assert.equal(R({ outlet: "" }).newest.outlet, "espn.com");
  const undated = R({ date: null }, (x) => { x.content[1].content[0].page_age = null; return x; });
  assert.equal(undated.newest.date, null); assert.match(undated.note, /no date/); assert.equal(undated.recent, false);
  const old = R({}, (x) => { x.content[1].content[0].page_age = "9 days ago"; return x; });
  assert.equal(old.recent, false); assert.match(old.note, /^Nothing newer than \w{3} \d\d-\d\d was found/);
  assert.equal(R({ date: "2099-01-01" }, (x) => { x.content[1].content[0].page_age = null; return x; }).newest.date, null);
  assert.equal(R({}, (x) => { x.usage.server_tool_use.web_search_requests = 0; return x; }).newest, null);
  assert.equal(R({}, (x) => { x.content[2].text = "sorry"; return x; }).newest, null);
  assert.equal(R({}, (x) => { x.content[2].text = '{"report": null}'; return x; }).newest, null);
});

test("the prompt: the rule, the league's rules, and the tool are the same for every manager", () => {
  assert.match(GENERAL, /The news never changes a number: the engine's own entry for him still rules/);
  assert.match(GENERAL, /never a manager's name, a plan, a move or an offer/);
  assert.match(GENERAL, /No group-chat claim can be posted while the Monday window is open/);
  assert.doesNotMatch(GENERAL, /A claim can be posted any day/);
  assert.match(GENERAL, /can't be dropped until the next day/);
  assert.match(GENERAL, /2-for-1 trade opened uses one of that week's adds/);
  assert.match(GENERAL, /return ramp/);
  assert.match(GENERAL, /every NBA game of the last three seasons/);
  assert.match(TRADES_RULES, /approved in the next Monday window/);
  assert.doesNotMatch(TRADES_RULES, /nobody approves/i);
  const a = buildRequest(env, "Marcus", "{}", [], "d"), b = buildRequest(env, "Tyler", "{}", [], "d");
  assert.deepEqual(a.tools, b.tools);
  assert.deepEqual(a.system.slice(0, 2), b.system.slice(0, 2));
  assert.ok(a.tools.some((t) => t.name === NEWS_DEF.name));
  assert.ok(!JSON.stringify(newsRequest(env, { player: "X Y", about: "news", domains: ["a.com"] })).includes("Marcus"));
});

test("the switches as shipped: moves and trade offers on for everyone (Nick, 2027-01-01), bets off", () => {
  const t = rd("../wrangler.toml");
  assert.match(t, /^BETS_LIVE = "false"$/m);
  for (const k of ["TRADES_LIVE", "MOVES_LIVE"]) assert.match(t, new RegExp(`^${k} = "true"$`, "m"));
});

// ================================================================== s.3 the chip, and T2's two sides again

test("the chip: his open received offers only, and nothing while offers are off", () => {
  const got = (state) => ({ mine: false, state }), sent = { mine: true, state: "open" };
  assert.equal(offersChip([got("open"), sent, got("declined"), got("accepting")], true), "1 offer waiting");
  assert.equal(offersChip([got("open"), got("open")], true), "2 offers waiting");
  assert.equal(offersChip([sent, got("accepted")], true), null);
  assert.equal(offersChip([got("open")], false), null);
  assert.equal(offersChip(null, true), null);
});

const TRADE = "Marcus trade Dana: gives Leo Vance; gets Kai Brandt";
const BACK = "Dana trade Marcus: gives Kai Brandt; gets Leo Vance, Omar Tull";
const card = (a, b) => ({ head: "Trade priced", cols: [a, b], sides: [], drops: [], rows: [], picks: [], foot: [] });
async function priced(m, trade) {
  const [st, b] = await J(await call("/price", as(m, { chat_id: CHAT, moves: trade, kind: "trade" })));
  assert.equal(st, 200, JSON.stringify(b));
  const other = m === "Marcus" ? "Dana" : "Marcus";
  assert.equal((await call(`/price_job/${b.job.id}`, null, { ...RUN, method: "GET" })).status, 200);
  assert.equal((await call("/price_result", { job: b.job.id, verdict: "answered", summary: "priced", run: "r",
    result: { kind: "trade", card: card(m, other), card_partner: card(other, m), summary_partner: "his side" } }, RUN)).status, 200);
  return b.job.id;
}
const offers = async (m) => (await J(await call("/offer_status", as(m))))[1];
const send = async (m, job, extra = {}) => J(await call("/offer_send", as(m, { job, ...extra })));

test("the two-sided path with both on the list: send, his side, counter, decline, withdraw, accept, expiry", async () => {
  env.TRADES_LIVE = "Marcus,Dana";
  for (const m of MGRS) await signUp(m);
  await putSnap();
  const seen = net();
  // send, and the view from the other side
  let [st, b] = await send("Marcus", await priced("Marcus", TRADE));
  assert.equal(st, 200, JSON.stringify(b));
  let d = await offers("Dana");
  assert.equal(d.live, true); assert.deepEqual(d.offers[0].card.cols, ["Dana", "Marcus"]);
  assert.equal(offersChip(d.offers, d.live), "1 offer waiting");
  assert.equal(offersChip((await offers("Marcus")).offers, true), null);
  for (const m of ["Tyler", "Jordan"]) assert.deepEqual(await offers(m), { live: false, offers: [] });
  // counter
  [st] = await send("Dana", await priced("Dana", BACK), { counter: d.offers[0].id });
  assert.equal(st, 200);
  let me = await offers("Marcus");
  assert.deepEqual(me.offers.map((o) => o.state).sort(), ["countered", "open"]);
  assert.equal(offersChip(me.offers, true), "1 offer waiting");
  // decline
  const cid = me.offers.find((o) => o.state === "open").id;
  assert.equal((await call("/offer_decline", as("Dana", { offer: cid }))).status, 403);
  assert.equal((await call("/offer_decline", as("Tyler", { offer: cid }))).status, 403);
  assert.equal((await call("/offer_decline", as("Marcus", { offer: cid }))).status, 200);
  assert.equal(offersChip((await offers("Marcus")).offers, true), null);
  // withdraw
  [, b] = await send("Marcus", await priced("Marcus", TRADE));
  assert.equal((await call("/offer_withdraw", as("Dana", { offer: b.offer.id }))).status, 403);
  assert.equal((await call("/offer_withdraw", as("Marcus", { offer: b.offer.id }))).status, 200);
  assert.equal((await offers("Dana")).offers.find((o) => o.id === b.offer.id).state, "withdrawn");
  // accept: checked first, then a record
  [, b] = await send("Marcus", await priced("Marcus", TRADE));
  const n = seen.github.length;
  assert.equal((await call("/offer_accept", as("Dana", { offer: b.offer.id }))).status, 200);
  assert.equal(offersChip((await offers("Dana")).offers, true), null);
  const check = seen.github[n].inputs.job;
  const [, jb] = await J(await call(`/price_job/${check}`, null, { ...RUN, method: "GET" }));
  assert.equal(jb.kind, "trade_check");
  await call("/price_result", { job: check, verdict: "answered", summary: "passes", result: { ok: true } }, RUN);
  for (const m of ["Marcus", "Dana"]) assert.equal((await offers(m)).offers.find((o) => o.id === b.offer.id).state, "accepted");
  // expiry (his third pricing of the day was the last: the row is put in as a fourth would be)
  env.DB.raw.prepare("INSERT INTO offers (id, sender, receiver, pair, trade, job, state, created, until, expires, priced) VALUES (?, 'Marcus', 'Dana', 'Dana|Marcus', ?, 'j', 'open', 1, '2026-01-05', 2, '{}')")
    .run("EEEEEEEEEEEEEEEEEEEEEE", TRADE);
  await offers("Dana");
  assert.equal(env.DB.raw.prepare("SELECT state FROM offers WHERE id = 'EEEEEEEEEEEEEEEEEEEEEE'").get().state, "expired");
});

test("the two-sided path with one off the list: nothing is sent, shown or answered", async () => {
  env.TRADES_LIVE = "Marcus,Dana";
  for (const m of MGRS) await signUp(m);
  await putSnap();
  net();
  const [, b] = await send("Marcus", await priced("Marcus", TRADE));
  env.TRADES_LIVE = "Marcus";                                             // Dana comes off with an offer waiting
  const d = await offers("Dana");
  assert.deepEqual(d, { live: false, offers: [] });
  assert.equal(offersChip(d.offers, d.live), null);
  for (const p of ["accept", "decline", "reprice", "seen"]) {
    assert.equal((await call(`/offer_${p}`, as("Dana", { offer: b.offer.id, chat_id: CHAT }))).status, 403, p);
  }
  await call("/offer_withdraw", as("Marcus", { offer: b.offer.id }));
  const [st, r] = await send("Marcus", await priced("Marcus", TRADE));
  assert.equal(st, 403); assert.match(r.error, /Dana's GM doesn't take trade offers yet/);
});

test("every route GM6 touches refuses without its token", async () => {
  await signUp("Marcus");
  assert.equal((await call("/snapshot", snapOf(), { origin: null })).status, 401);
  assert.equal((await call("/snapshot", snapOf(), { origin: null, auth: "Bearer no" })).status, 401);
  assert.equal((await call("/snapshot", snapOf(), { auth: "Bearer up" })).status, 403);     // never from a browser
  for (const p of ["/chat", "/move_status", "/offer_status"]) assert.equal((await call(p, { manager: "Marcus", token: "x".repeat(30), message: "m" })).status, 401, p);
});
