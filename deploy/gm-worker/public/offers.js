// T2 (claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_2026-12-10.md): the trade offers' pure parts. app.js draws them
// from POST /offer_status (his own offers only, sent and received); test/t2.test.js tests these.
//
//   - the line at the top of his chat ("Trade offers · 1 from Marcus · 1 sent"), which opens into one card per offer;
//   - a received offer's card: the trade priced from HIS side (the engine's strings: card_partner, or his free
//     re-price), Accept / Decline / Counter, and "Re-price (free)" when a newer run came since it was priced;
//   - the footer of his own trade result card: "Send to Dana" (or "... as your counter"), then the offer's state;
//   - a received offer's card in his chat, stored once as an "offer" card turn {oid, from, trade}: the GM reads it as
//     "[Trade offer from Marcus: ...]". Every card is UI, never model text.

export const OPOLL_MS = 10000;          // while an Accept is being checked or a re-price runs
export const OPOLL_IDLE_MS = 60000;     // while an offer is open
export const ACCEPTED_NOTE = "Do it on Yahoo and post it in the group chat; it takes effect the Monday after.";
const OPEN = ["open", "accepting"];

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export function md(iso) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(iso || ""));
  if (!m) return "";
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return `${DOW[d.getUTCDay()]} ${m[2]}-${m[3]}`;
}
// "12-12" on the league clock, from an ISO time
export function dayOf(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", month: "2-digit", day: "2-digit" })
    .format(d).replace("/", "-");
}
export function clockOf(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", hour: "numeric", minute: "2-digit" }).format(d);
}

const HEAD = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+trades?\s+([A-Za-z][A-Za-z .'-]*?)\s*:/i;
// The other manager of his trade (the head's other name), or null.
export function partnerOf(moves, me) {
  const h = HEAD.exec(String(moves || ""));
  if (!h) return null;
  const a = h[1].trim(), b = h[2].trim();
  if (a.toLowerCase() === String(me).toLowerCase()) return b;
  if (b.toLowerCase() === String(me).toLowerCase()) return a;
  return null;
}

const isOpen = (v) => OPEN.includes(v?.state);
// An open offer from `who` to him (his reply to it is a counter).
export const openFrom = (offers, who) => (offers || []).find((v) => !v.mine && v.from === who && isOpen(v)) || null;

// The line at the top of his chat, or null when he has no offers to show.
export function offersSummary(list) {
  if (!Array.isArray(list) || !list.length) return null;
  const got = list.filter((v) => !v.mine && isOpen(v));
  const sent = list.filter((v) => v.mine && isOpen(v)).length;
  const bits = [];
  if (got.length) {
    const names = [...new Set(got.map((v) => v.from))];
    bits.push(`${got.length} from ${names.join(" and ")}`);
  }
  if (sent) bits.push(`${sent} sent`);
  if (!bits.length) bits.push(`${list.length} recent`);
  return `Trade offers · ${bits.join(" · ")}`;
}

// GM6: the chip beside the day's messages: his received offers still waiting for him ("1 offer waiting"), or null. Never
// while offers are off for him, and never for one he sent or one already being accepted.
export function offersChip(list, live) {
  if (live !== true || !Array.isArray(list)) return null;
  const n = list.filter((v) => !v.mine && v.state === "open").length;
  return n ? `${n} offer${n === 1 ? "" : "s"} waiting` : null;
}

// When it was priced, as his card says it.
function pricedLine(v) {
  const at = clockOf(v.priced_at);
  if (v.repriced) return `Re-priced from your side${at ? ` at ${at}` : ""} (free)`;
  return v.mine ? `Your pricing${at ? `, ${at}` : ""}` : `Priced by ${v.from}${at ? ` at ${at}` : ""}, shown from your side`;
}

// One offer's card. v: the Worker's offerView. -> {head, sub, note, reason, spin, buttons, tone, table}
//   buttons: received open ["decline", "counter", "accept"] (+ "reprice" when a newer run came since), sent open ["withdraw"]
export function offerCardView(v) {
  const other = v.mine ? v.to : v.from;
  const base = { head: "", sub: "", note: "", reason: "", spin: false, buttons: [], tone: "", table: null };
  const until = v.until ? `Open until ${md(v.until)}` : "";
  switch (v.state) {
    case "open": {
      const out = { ...base, table: v.card || null, sub: pricedLine(v), reason: v.reason || "" };
      if (v.mine) return { ...out, head: `Sent to ${other}`, note: `${until}${until ? " · " : ""}only ${other} sees it`, buttons: ["withdraw"] };
      const notes = [until];
      const buttons = ["decline", "counter", "accept"];
      if (v.repricing) notes.push("Re-pricing from your side (free) · a few minutes");
      else if (v.moved) { notes.push("A newer run came since it was priced."); buttons.unshift("reprice"); }
      return { ...out, head: `Trade offer from ${other}`, note: notes.filter(Boolean).join(" · "), buttons };
    }
    case "accepting":
      return { ...base, head: v.mine ? `Sent to ${other}` : "Accepting", spin: true, table: v.card || null,
        note: v.mine ? `${other} is accepting it: checking it against the latest rosters and picks.`
          : "Checking it against the latest rosters and picks · about a minute." };
    case "accepted":
      return { ...base, head: `Accepted ${dayOf(v.accepted_at)}`, note: ACCEPTED_NOTE, tone: "ok" };
    case "declined":
      return { ...base, head: "Declined", note: v.mine ? `${other} declined it.` : "You declined it.", tone: "off" };
    case "countered":
      return { ...base, head: "Countered", note: v.mine ? `${other} sent a counter: it's under Trade offers.` : "You sent a counter.", tone: "off" };
    case "withdrawn":
      return { ...base, head: "Withdrawn", note: v.mine ? "You withdrew it." : `${other} withdrew it.`, tone: "off" };
    case "undone":                                         // FX7: Nick took it back (scripts/gm_takeback.py)
      return { ...base, head: "Taken back", note: "The trade was never made.", tone: "off" };
    case "expired":
      return { ...base, head: "Expired", note: "It wasn't answered in time.", tone: "off" };
    default:
      return { ...base, head: String(v.state || "") };
  }
}

// The footer of HIS trade result card: Send (or how the offer he sent from it stands). null: nothing to draw.
//   -> {label: "Send to Dana" | "Send to Dana as your counter" | null, line, buttons: [] | ["send"] | ["withdraw"], offer}
export function sendView(card, offers, live, me) {
  if (!live || !card?.job || card.offer || !card.trade) return null;
  const o = (offers || []).find((v) => v.mine && v.job === card.job) || null;
  if (o) {
    const c = offerCardView(o);
    const line = o.state === "open" ? `Sent to ${o.to}${o.until ? ` · open until ${md(o.until)}` : ""}`
      : o.state === "accepted" ? `Accepted ${dayOf(o.accepted_at)}. ${ACCEPTED_NOTE}` : `${c.head}: ${c.note}`;
    return { label: null, line, reason: o.state === "open" ? (o.reason || "") : "", buttons: o.state === "open" ? ["withdraw"] : [], offer: o };
  }
  const to = partnerOf(card.moves, me);
  if (!to) return null;
  const counter = openFrom(offers, to);
  return { label: counter ? `Send to ${to} as your counter` : `Send to ${to}`, buttons: ["send"], offer: null, reason: "",
    line: counter ? `It answers ${to}'s open offer, which then closes.` : `Only ${to} sees it, priced from his side; it's free for him.` };
}

// The card his page puts in his chat when an offer arrives (stored once, encrypted like every turn).
export const offerCard = (v) => ({ kind: "offer", oid: v.id, from: String(v.from || ""), trade: String(v.trade || "").slice(0, 400) });
// What the GM sees of it in the history.
export const offerCardText = (c) => `[Trade offer from ${c.from}: ${c.trade}]`;

// Poll fast while something runs, slowly while an offer is open.
export const offersBusy = (list) => Array.isArray(list) && list.some((v) => v.state === "accepting" || v.repricing);
export const offersOpen = (list) => Array.isArray(list) && list.some(isOpen);
