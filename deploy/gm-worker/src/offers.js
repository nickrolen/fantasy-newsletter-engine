// T2 (claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_2026-12-10.md; Nick 12-10, DESIGN_DECISIONS_2026-12-10 "Trades between
// managers through the GMs"): TRADE OFFERS between two managers, through their GMs. The pure parts (src/index.js holds
// the routes and the D1 table "offers"):
//
//   SEND      A prices a trade (propose_trade: 1 of his pricings) and taps "Send to <B>" on its result card. The Worker
//             takes the trade text and A's priced result from A's OWN price job (never from the page or the model), A
//             from the session and B from the trade's parsed head. One offer per priced trade; one open offer between
//             two managers at a time: sending to B while B's offer to A is open is A's COUNTER (B's closes "countered").
//   RECEIVE   B's page shows it ("Trade offers · 1 from Marcus" at the top, and a card in his chat): the trade priced
//             from HIS side (the engine's card_partner: the same numbers, his column first), Accept / Decline /
//             Counter. FREE for B. When a newer run came since the pricing, "Re-price (free)" prices it again from
//             his side (a price job counted 0: his day's pricings never move).
//   ACCEPT    a RECORD only (Nick): the engine re-checks the trade's rules on today's files first (ask.yml, the job's
//             kind "trade_check": gm_trade.check_live, nothing priced; GM6: the trade then goes through Yahoo and the
//             group chat as any trade does, LEAGUE_RULES rule 13), then both cards read "Accepted <date>: do it
//             on Yahoo; it takes effect the Monday after (rule 13)". No issue, no post, no bot, no state written.
//   PRIVATE   an offer's text, prices and existence reach only A's and B's routes, prompts and pages. Once accepted,
//             the agreed trade's TEXT (never its prices) is listed to every GM (AGREED_PUBLIC; a decision for Nick).
//   EXPIRY    open until answered, withdrawn, or the end of the second Monday window day after it was sent (its
//             pricing is two windows old), and never past the trade deadline (the snapshot's league.trade_deadline).
//   SWITCH    TRADES_LIVE (wrangler.toml): "false" (nobody), "true" (everyone), or a comma list of managers (a test).
//             Both sides must be live to send; each side's page and routes only while he is.

export const OFFER_ID_RE = /^[A-Za-z0-9_-]{22}$/;     // 16 random bytes, base64url (the chats' id rule)
export const OPEN_STATES = ["open", "accepting"];
export const OPEN = "('open', 'accepting')";
export const LIST_DAYS = 14;              // a closed offer stays on both pages (and in both GMs) for two weeks
export const GM_DAYS = 7;                 // ... in the two GMs' blocks, a week
export const AGREED_DAYS = 14;            // an agreed trade is listed to every GM for two weeks
export const PAYLOAD_TTL_S = 86400;       // a closed offer's prices go a day after it closes
export const TEXT_TTL_DAYS = 30;          // a closed offer's trade text goes after 30 days (an accepted one stays: a record)
export const SUMMARY_CHARS = 3000;        // one offer's engine text in a GM's block
export const AGREED_PUBLIC = true;        // T2 default (decision for Nick): after Accept every GM knows the agreed trade

export class OfferRefused extends Error {}

// TRADES_LIVE: "true" (every manager), "false" or unset (nobody), or a comma list (only those managers).
export function tradesLive(env, m = null) {
  const v = String(env.TRADES_LIVE || "").trim();
  if (v.toLowerCase() === "true") return true;
  if (!v || v.toLowerCase() === "false" || !m) return false;
  return v.split(",").map((x) => x.trim()).includes(m);
}

const HEAD_RE = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+trades?\s+([A-Za-z][A-Za-z .'-]*?)\s*:/i;
// The trade's two managers, from its head (the text is normTrade's: both are the league's managers).
export function partiesOf(managers, trade) {
  const h = HEAD_RE.exec(String(trade || ""));
  const isMgr = (s) => managers.find((x) => x.toLowerCase() === String(s).trim().toLowerCase()) || null;
  const a = h ? isMgr(h[1]) : null, b = h ? isMgr(h[2]) : null;
  if (!a || !b || a === b) throw new OfferRefused("that isn't a trade between two of the league's managers");
  return [a, b];
}
export const pairOf = (a, b) => [a, b].sort().join("|");

// ------------------------------------------------------------------ the league clock (Pacific)
const PAC = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit",
  day: "2-digit", hour: "2-digit", hourCycle: "h23" });
function pacParts(ms) {
  const o = {};
  for (const p of PAC.formatToParts(new Date(ms))) o[p.type] = p.value;
  return o;
}
export function pacificDay(ms) {
  const o = pacParts(ms);
  return `${o.year}-${o.month}-${o.day}`;
}
// The first instant of the day after `isoDay`, Pacific (daylight saving included), in unix seconds.
export function dayEndSec(isoDay) {
  const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(String(isoDay || ""));
  if (!m) throw new OfferRefused("not a day");
  const next = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] + 1));
  const want = next.toISOString().slice(0, 10);
  for (const h of [8, 7]) {                 // PST is UTC-8, PDT UTC-7
    const t = Date.UTC(next.getUTCFullYear(), next.getUTCMonth(), next.getUTCDate(), h);
    const o = pacParts(t);
    if (`${o.year}-${o.month}-${o.day}` === want && o.hour === "00") return t / 1000;
  }
  throw new OfferRefused("the league clock couldn't place that day");
}

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export function md(iso) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(iso || ""));
  if (!m) return "";
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return `${DOW[d.getUTCDay()]} ${m[2]}-${m[3]}`;
}

// The trade deadline from the snapshot (gm_snapshot: league.trade_deadline). Missing: refused, never defaulted.
export function deadlineOf(snap) {
  const d = snap?.league?.trade_deadline;
  if (typeof d !== "string" || !/^\d{4}-\d\d-\d\d$/.test(d)) {
    throw new OfferRefused("the league snapshot doesn't carry the trade deadline yet: offers start after the next run");
  }
  return d;
}
export function pastDeadline(snap, nowMs = Date.now()) {
  return pacificDay(nowMs) > deadlineOf(snap);
}

// When an offer sent at sentMs expires: the end (Pacific) of the second window day (a fantasy week's first day, the
// snapshot's league.weeks) after the day it was sent, never past the end of the deadline's day. -> {until, expires}.
export function expiryOf(snap, sentMs = Date.now()) {
  const dl = deadlineOf(snap);
  const weeks = snap?.league?.weeks;
  if (!weeks || typeof weeks !== "object" || !Object.keys(weeks).length) {
    throw new OfferRefused("the league snapshot has no week calendar yet: offers start after the next run");
  }
  const sent = pacificDay(sentMs);
  const windows = [...new Set(Object.values(weeks).map((w) => (Array.isArray(w) ? w[0] : null))
    .filter((d) => typeof d === "string" && /^\d{4}-\d\d-\d\d$/.test(d) && d > sent))].sort();
  let until = windows.length >= 2 ? windows[1] : dl;
  if (until > dl) until = dl;
  return { until, expires: dayEndSec(until) };
}

// ------------------------------------------------------------------ the views

const parse = (t) => { if (!t) return null; try { return JSON.parse(t); } catch { return null; } };

// The card a manager sees: the sender his own pricing's card; the receiver his free re-price (his side) when there is
// one, else the sender's pricing from HIS side (card_partner; an engine before T2 had none: the sender's own card).
function shownCard(r, mine) {
  const pr = parse(r.priced), rp = mine ? null : parse(r.repriced);
  if (rp?.result?.card) return { card: rp.result.card, res: rp, repriced: true };
  if (!pr?.result) return { card: null, res: pr, repriced: false };
  return { card: mine ? pr.result.card : (pr.result.card_partner || pr.result.card), res: pr, repriced: false };
}

// One offer as m's page sees it (his own offers only: the routes never pass another manager's row).
export function offerView(r, m, snapAt = null) {
  const mine = r.sender === m;
  const s = shownCard(r, mine);
  const pricedAt = s.res?.priced_at || null;
  const moved = !mine && r.state === "open" && !!snapAt && !!pricedAt && Date.parse(snapAt) > Date.parse(pricedAt);
  return { id: r.id, mine, from: r.sender, to: r.receiver, trade: r.trade || null, state: r.state, created: r.created,
    expires: r.expires, until: r.until || null, parent: r.parent || null, countered_by: r.countered_by || null,
    reason: r.reason || null, accepted_at: r.accepted_at || null, finished: r.finished || null,
    job: mine ? r.job : null, card: s.card && typeof s.card === "object" ? s.card : null,
    priced_at: pricedAt, run: s.res?.run || null, repriced: s.repriced,
    repricing: !mine && ["pending", "running"].includes(r.rstate), moved, posted: mine || !!r.chat_seen };
}

// What a manager can't do to an offer in its state (a 409's words).
export function offerStateText(r) {
  return { undone: "Nick took it back: it was never made", accepting: "it's being accepted", accepted: "it's already accepted", declined: "it was declined",
    withdrawn: "it was withdrawn", countered: "it was countered", expired: "it has expired" }[r.state] || `it is ${r.state}`;
}

// ------------------------------------------------------------------ what the GMs read

export const TRADES_RULES = `Trade offers to another manager (through his GM; private until accepted):
- A trade priced with propose_trade has "Send to <Manager>" on its result card: only HIS tap sends it, with that pricing, to that manager's GM. You never send, withdraw, accept, decline or counter anything yourself: say what he can tap.
- An offer is private: only the two managers see it until it's accepted. Never mention it to anyone else, and never guess at offers between other managers (you can't see them).
- A received offer shows at the top of his chat, priced from his side: Accept, Decline or Counter. Viewing it is free; when a newer run came since it was priced, "Re-price (free)" prices it again from his side without using any of his pricings.
- To counter, help him word the trade he wants instead (his side first) and propose_trade it: that uses 1 of his pricings. Then he taps "Send to <Manager> as your counter", and the offer he countered closes. Counters are unlimited; each is a new priced offer.
- Accept is a record only: the engine first re-checks the trade's rules on the latest rosters and picks (about a minute). Then both managers make the trade in Yahoo themselves and post it in the group chat exactly as agreed, every player and pick. On a full roster Yahoo makes the side getting more players attach a drop: it goes at the end of the same post ("; Nick drops <player>"), never as a move of its own (dropping him first cancels the trade). It's approved in the next Monday window and takes effect then (rule 13); it can't be approved once a player in it has started that day's game.
- An offer stays open until it's answered, withdrawn, or the end of the second Monday window day after it was sent; none after the trade deadline.
- His offers are listed below, with their numbers (the engine's, from the run each names): quote them as given; the picks are never in the odds or the money.`;

const STATE_WORD = { open: "open", accepting: "being accepted (the rules are being re-checked)", accepted: "accepted",
  declined: "declined", withdrawn: "withdrawn", countered: "countered", expired: "expired",
  undone: "taken back by Nick: the trade was never made" };

// His offers (rows where he is the sender or the receiver), for his block. Prices only for an open one.
export function offersText(rows, m) {
  if (!rows.length) return "His trade offers: none open.";
  const out = ["His trade offers (only he and the other manager see these):"];
  for (const r of rows) {
    const mine = r.sender === m, other = mine ? r.receiver : r.sender;
    const when = r.state === "accepted" && r.accepted_at ? ` on ${md(r.accepted_at.slice(0, 10))}` : "";
    const until = OPEN_STATES.includes(r.state) && r.until ? `, open until ${md(r.until)}` : "";
    const word = r.state === "countered" ? (mine ? `countered by ${other}` : "countered by him") : STATE_WORD[r.state] || r.state;
    out.push(`- ${mine ? `Sent to ${other}` : `Received from ${other}`} (${word}${when}${until}): ${r.trade || "(the trade's text has gone)"}`);
    if (r.reason && OPEN_STATES.includes(r.state)) out.push(`  Accept was refused: ${String(r.reason).slice(0, 600)}`);
    if (OPEN_STATES.includes(r.state)) {
      const rp = mine ? null : parse(r.repriced), pr = parse(r.priced);
      const res = rp || pr;
      const text = rp ? rp.summary : mine ? pr?.summary : (pr?.result?.summary_partner || pr?.summary);
      if (text) {
        const who = rp ? "re-priced from his side" : mine ? "priced by him" : `priced by ${other}, shown from his side`;
        out.push(`  The engine's numbers (${who}${res?.run ? `, on ${res.run}` : ""}):\n${String(text).slice(0, SUMMARY_CHARS)}`);
      }
    }
  }
  return out.join("\n");
}

// The league's agreed trades (every GM's, AGREED_PUBLIC): the text and the day, never the prices.
export function agreedText(rows) {
  if (!rows.length) return "";
  return ["Agreed trades (a record: each counts once the two managers make it in Yahoo, and takes effect the Monday after):",
    ...rows.map((r) => `- ${r.sender} and ${r.receiver} agreed on ${md(String(r.accepted_at || "").slice(0, 10))}: ${r.trade}`)].join("\n");
}
