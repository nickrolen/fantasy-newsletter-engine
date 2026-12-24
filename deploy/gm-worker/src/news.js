// GM6 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md s.2): the GM looks up a player's health or news.
//
// PRIVATE BY SHAPE, not by promise: the GM names a player and "injury" or "news", nothing else. The Worker matches the
// name to a real player (the hub's list), then makes a SEPARATE call to Claude with web search that holds only his full
// name, his NBA team, today's date and fixed basketball words. The chat, the manager, his plans and offers are never in
// it, so they can't reach a search query.
//
// TRUST AND DATES are the injury drafter's (modules/injury_drafts: trusted_host, source_time, AF2 and IF1), on the
// snapshot's player_news (config injury_drafts.trusted_domains, fresh_hours): no copy of the list lives here. A source
// counts only when its URL is one the search returned AND its host is on the list; its day is the page's own, never
// newer than the search engine says. No list in the snapshot: no search.
//
// At most MAX_NEWS searches a message (each call: max_uses 1). A search never changes a number (prompt.js says so).
import { dayEndSec, pacificDay } from "./offers.js";

export const NEWS = "player_news";
export const MAX_NEWS = 2;
export const NEWS_TIMEOUT_MS = 60000;
export const NEWS_LIMIT_TEXT = `News limit reached: this message has used its ${MAX_NEWS} searches. Answer with what you have.`;

export const NEWS_DEF = {
  name: NEWS,
  description: "Search the news for ONE NBA player's health or news, on the outlets the league's injury checks trust. Gives the "
    + "newest report found, its outlet and its date, beside what the engine has for him. Only for a player's health or "
    + "news, and only when the snapshot doesn't settle it. At most 2 a message.",
  input_schema: { type: "object", properties: {
    player: { type: "string", description: "The player's full name, nothing else" },
    about: { type: "string", enum: ["injury", "news"], description: "injury: his health and return; news: anything else about him" } },
  required: ["player", "about"] },
};

export const NEWS_SYSTEM = "You look up the newest report on one NBA player. Search the web once, then answer with ONE JSON object and "
  + "nothing else: no preamble, no code fence.";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

// The snapshot's rules for a search, or null (the config's keys are missing: no search).
export function newsRules(snap) {
  const r = snap?.player_news;
  const ds = r?.trusted_domains;
  if (!Array.isArray(ds) || !ds.length || !ds.every((d) => typeof d === "string" && d) || !(Number(r.fresh_hours) > 0)) return null;
  return { domains: ds, freshHours: Number(r.fresh_hours) };
}

export function newsRequest(env, { player, team = "", about, domains, nowMs = Date.now() }) {
  const day = pacificDay(nowMs);
  const words = `${MONTHS[Number(day.slice(5, 7)) - 1]} ${Number(day.slice(8))}`;
  const injury = about === "injury";
  return {
    model: env.MODEL,
    max_tokens: 3000,
    thinking: { type: "adaptive" },
    output_config: { effort: "low" },
    system: NEWS_SYSTEM,
    tools: [{ type: "web_search_20250305", name: "web_search", max_uses: 1 }],
    messages: [{ role: "user", content: [
      `Today is ${day} (US Pacific).`,
      `Player: ${player}${team ? ` (${team})` : ""}`,
      injury ? "Find: the newest report on his health: the injury, his status, when he's expected back."
        : "Find: the newest basketball news about him.",
      `Search for exactly: ${player} ${injury ? "injury" : "NBA news"} ${words}`,
      "",
      "Rules:",
      "1. Use only what your search results say. url must be a page your search returned.",
      `2. Trusted outlets: ${domains.join(", ")} (and their subdomains). Give the newest report from one of them. Only if none has `
        + "one, give the newest from another site.",
      "3. says: one plain sentence, in your own words. Never add a return date or a duration the page doesn't give.",
      "4. date: the day the page itself says it was published or updated (YYYY-MM-DD); published: that moment with its UTC offset "
        + "when the page shows a time. null when the page shows none: never guess one, never today's date unless the page says it.",
      "5. report is null when no result is about this.",
      "",
      'The JSON object: {"report": {"says": "...", "outlet": "...", "url": "https://...", "date": "YYYY-MM-DD", "published": null}}',
    ].join("\n") }],
  };
}

// modules/injury_drafts.url_host / trusted_host: the host the url really goes to; a listed domain or its subdomain.
export function urlHost(url) {
  const u = String(url || "");
  if (/[\\\s]/.test(u)) return "";
  try {
    const x = new URL(u);
    return x.protocol === "https:" || x.protocol === "http:" ? x.hostname.toLowerCase().replace(/\.$/, "") : "";
  } catch { return ""; }
}
export function trustedHost(url, domains) {
  const h = urlHost(url);
  return !!h && domains.some((d) => h === d || h.endsWith(`.${d}`));
}
const normUrl = (u) => String(u || "").trim().split("#")[0].replace(/\/$/, "");

const DAY = /^(\d{4})-(\d\d)-(\d\d)$/;
const startOf = (iso) => {                         // the day's first instant on the league clock, ms
  const m = DAY.exec(iso);
  const d = m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])) : null;
  if (!d || d.toISOString().slice(0, 10) !== iso) return null;
  return dayEndSec(new Date(d.getTime() - 86400e3).toISOString().slice(0, 10)) * 1000;
};
const instant = (s) => {
  const t = /^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:?\d\d)$/.test(String(s || "")) ? Date.parse(s) : NaN;
  return Number.isFinite(t) ? t : null;
};
// The search engine's page_age: {ms, day: true for a bare day} or null.
export function pageAge(text, nowMs) {
  const s = String(text || "").trim();
  const t = instant(s);
  if (t !== null) return { ms: t };
  let m = /^(\d+)\s+(minute|hour|day|week)s?\s+ago$/i.exec(s);
  if (m) return { ms: nowMs - Number(m[1]) * { minute: 60e3, hour: 3600e3, day: 86400e3, week: 604800e3 }[m[2].toLowerCase()] };
  if (DAY.test(s)) return startOf(s) === null ? null : { ms: startOf(s), day: s };
  m = /^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$/.exec(s);
  const mo = m ? MONTHS.findIndex((x) => x.toLowerCase() === m[1].toLowerCase() || x.slice(0, 3).toLowerCase() === m[1].toLowerCase()) : -1;
  if (mo < 0) return null;
  const iso = `${m[3]}-${String(mo + 1).padStart(2, "0")}-${m[2].padStart(2, "0")}`;
  return startOf(iso) === null ? null : { ms: startOf(iso), day: iso };
}
// injury_drafts.source_time: its published moment, else its day's start; never newer than page_age. null: undated.
export function sourceTime(r, age, nowMs) {
  let t = instant(r?.published);
  if (t === null && DAY.test(String(r?.date || ""))) t = startOf(r.date);
  const pa = pageAge(age, nowMs);
  if (pa && pa.day) { if (t === null || pa.day < pacificDay(t)) t = pa.ms; } else if (pa && (t === null || pa.ms < t)) t = pa.ms;
  return t === null || t > nowMs ? null : t;           // a day still to come dates nothing
}
const DOW = new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", weekday: "short", month: "2-digit", day: "2-digit" });
export const dayWords = (ms) => {
  const p = Object.fromEntries(DOW.formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  return `${p.weekday} ${p.month}-${p.day}`;
};

export function newsUsage(u) {
  return { input_tokens: u?.input_tokens || 0, output_tokens: u?.output_tokens || 0, cache_read: u?.cache_read_input_tokens || 0,
    cache_write: u?.cache_creation_input_tokens || 0, web_searches: u?.server_tool_use?.web_search_requests || 0 };
}

const clean = (s, n) => String(s || "").replace(/[\u0000-\u001f\u007f<>]/g, " ").replace(/\s+/g, " ").trim().slice(0, n);

// The API's answer -> what the GM reads. {newest: {says, outlet, site, date, url} | null, recent, note}
export function readNews(reply, rules, nowMs = Date.now()) {
  const blocks = Array.isArray(reply?.content) ? reply.content : [];
  const none = (note) => ({ newest: null, recent: false, note });
  if (!(reply?.usage?.server_tool_use?.web_search_requests > 0)) return none("The search didn't run: say you couldn't check the news.");
  const found = new Map();
  for (const b of blocks) {
    if (b?.type !== "web_search_tool_result" || !Array.isArray(b.content)) continue;
    for (const r of b.content) if (r?.type === "web_search_result" && typeof r.url === "string") found.set(normUrl(r.url), r);
  }
  const text = blocks.filter((b) => b?.type === "text").map((b) => b.text).join("");
  let r;
  try { r = JSON.parse(text.slice(text.indexOf("{"), text.lastIndexOf("}") + 1)).report; } catch { return none("The search's answer couldn't be read: say you couldn't check the news."); }
  const says = clean(r?.says, 400);
  const nothing = "Nothing from a trusted outlet was found: say so, and give no date.";
  if (!r || !says) return none(nothing);
  const hit = found.get(normUrl(r.url));
  if (!hit) return none(nothing);
  if (!trustedHost(r.url, rules.domains)) return none(`Only ${urlHost(r.url).replace(/^www\./, "")} had something, and it isn't a trusted outlet: say nothing trusted was found.`);
  const t = sourceTime(r, hit.page_age, nowMs);
  const site = urlHost(r.url).replace(/^www\./, "");
  const newest = { says, outlet: clean(r.outlet, 40) || site, site, date: t === null ? null : dayWords(t), url: r.url };
  if (t === null) return { newest, recent: false, note: "The page shows no date: say its date isn't known, and don't call it new." };
  const recent = nowMs - t <= rules.freshHours * 3600e3;
  return { newest, recent, note: recent ? "Cite the outlet and the date."
    : `Nothing newer than ${newest.date} was found: say so, with the outlet and the date.` };
}

export class NewsFailed extends Error {
  constructor(message, usage = null) { super(message); this.usage = usage; }     // usage: what it is taken to have cost
}
// D9: a search that was asked and never came back readable: Anthropic bills it, and doesn't say how much. About what one
// uses (its request, one page of results, a short answer).
export const NEWS_LOST = { web_searches: 1, input_tokens: 12000, output_tokens: 500 };
// The search itself. RAISES NewsFailed (plain words). -> {reading, usage}
export async function searchNews(env, q, rules, nowMs = Date.now()) {
  let r;
  try {
    r = await fetch("https://api.anthropic.com/v1/messages", { method: "POST",
      headers: { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" },
      body: JSON.stringify(newsRequest(env, { ...q, domains: rules.domains, nowMs })), signal: AbortSignal.timeout(NEWS_TIMEOUT_MS) });
  } catch { throw new NewsFailed("the news search didn't answer", NEWS_LOST); }
  if (!r.ok) throw new NewsFailed(`the news search failed (status ${r.status})`);
  let j;
  try { j = await r.json(); } catch { throw new NewsFailed("the news search's answer couldn't be read", NEWS_LOST); }
  return { reading: readNews(j, rules, nowMs), usage: newsUsage(j.usage) };
}
