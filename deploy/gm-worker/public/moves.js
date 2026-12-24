// GM4 (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES rule 17): the move cards' pure parts.
// app.js draws them; test/gm4.test.js tests these.
//
// Two card kinds live in the chat as assistant turns (pricing.js's CARD + JSON, encrypted like every turn):
//   move   the GM proposed a move: {mid, text}. What it shows comes from the Worker's view of that move
//          (POST /move_status): checking, the Confirm card, the ledger's refusal, "Check again", the receipt.
//   mdone  how it ended, stored once the page sees it: {mid, text, state: confirmed | refused | cancelled,
//          code, at (ms), reason}. It shows nothing itself (the move card shows it) and keeps the outcome
//          after the Worker's 2-day window, and tells the GM what happened.
//          FX7 (bug hunt D1): a confirmed move the ledger then refused is "notin" (Nick is ruling on it), and one he
//          ruled doesn't count "ruled_out": each is stored after the "confirmed" one, and the latest is the card's.
// The Confirm card is UI, never model text: the model can't write a card (pricing.js clean).
//
// G3c: the commissioner's QUEUED WINDOW MOVES use the same cards ("Nick queue: ...", "Nick queue cancel: Q3"): the
// card asks "Queue this window move?", and after his tap waits for the apply ("Queueing") before it reads
// "Queued: GM #K7Q2 ..." (or "Not queued: <the reason>" when the ledger refused it at the apply). No group-chat post.

export const MPOLL_MS = 10000;        // while a check runs
export const MPOLL_IDLE_MS = 30000;   // while a Confirm card waits (it can expire)
export const DONE_NOTE = "Nick will post it in the group chat.";

// "Hayden move: +Chet Holmgren to IL" -> "+Chet Holmgren to IL"; "Block: Hayden on the block X" -> "Trade block: on the block X"
export function moveBody(text) {
  const t = String(text || "").trim();
  let m;
  if ((m = QUEUE_HEAD.exec(t))) return m[1] ? `Cancel queued move ${t.slice(m[0].length).trim()}` : t.slice(m[0].length);   // G3c
  if ((m = /^\s*block\s*:\s*[A-Za-z][A-Za-z .'-]*?\s+(untouchable|on the block|remove|buying|selling|neutral|looking for|clear)\b\s*(.*)$/i.exec(t))) {   // R2a: looking for
    return `Trade block: ${m[1].toLowerCase()}${m[2] ? ` ${m[2]}` : ""}`;
  }
  return t.replace(/^\s*[A-Za-z][A-Za-z .'-]*?\s+move\s*:\s*/i, "");
}

// "2:14 PM" on the league clock
export function hmOf(ms) {
  const d = new Date(Number(ms));
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", hour: "numeric", minute: "2-digit" }).format(d);
}

export function doneText(code, ms) {
  return `Done: GM #${code}, ${hmOf(ms)}. ${DONE_NOTE}`;
}

// G3c
const QUEUE_HEAD = /^\s*[A-Za-z][A-Za-z .'-]*?\s+queue(\s+cancel)?\s*:\s*/i;
export const isQueue = (text) => QUEUE_HEAD.test(String(text || ""));
const isQueueCancel = (text) => { const m = QUEUE_HEAD.exec(String(text || "")); return !!(m && m[1]); };
export const QUEUED_NOTE = "The bot makes it at the window, about 12:05 AM; it's checked again there.";
export function queuedText(code, text) {
  return isQueueCancel(text) ? `Cancelled: GM #${code}. The bot won't make it.` : `Queued: GM #${code}. ${QUEUED_NOTE}`;
}

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// What a move card shows. card: the stored {mid, text}; v: the Worker's view of it (or null); done: its mdone
// turn (or null); nowS: unix seconds; again: a later move card with the same text (a "Check again" below).
// -> {head, text, line, note, reason, spin, buttons: [] | ["cancel", "confirm"] | ["again"], tone}
export function moveCardView(card, v, done = null, nowS = Date.now() / 1000, again = false) {
  const text = moveBody(v?.text || card?.text || "");
  const base = { head: "", text, line: "", note: "", reason: "", spin: false, buttons: [], tone: "" };
  if (isQueue(v?.text || card?.text)) return queueCardView(card, v, done, nowS, again, base);   // G3c
  // D1: the Worker's view first; the stored ending only once the Worker no longer lists it
  const end = v ? ({ needs_nick: "notin", ruled_out: "ruled_out", confirmed: "confirmed", applied: "confirmed" }[v.state] || null)
    : done?.state || null;
  const code = v?.code || done?.code, ms = v?.confirmed_ms || done?.at;
  if (end === "notin" || end === "ruled_out") {
    return { ...base, head: end === "notin" ? "It didn't go in" : "It doesn't count", reason: sentence(v?.reason || done?.reason || ""),
      note: end === "notin" ? `GM #${code}, ${hmOf(ms)}. Nick is ruling on it.` : `Nick ruled on it (GM #${code}).`, tone: "no" };
  }
  if (end === "confirmed" || done?.state === "confirmed") {
    return { ...base, head: "Move confirmed", note: doneText(code, ms), tone: "ok" };
  }
  if (done?.state === "refused" || v?.state === "refused") {
    return { ...base, head: "Not allowed", reason: sentence(done?.reason || v?.reason || "The engine refused it."), tone: "no" };
  }
  if (done?.state === "cancelled" || v?.state === "cancelled") return { ...base, head: "Cancelled", tone: "off" };
  if (!v) return { ...base, head: "Move", note: "Not confirmed." };
  if (v.state === "checking") {
    return { ...base, head: "Checking", spin: true, note: "About a minute. You can keep chatting; the card lands here." };
  }
  if (v.state === "checked" && (!v.expires || nowS <= v.expires)) {
    const until = v.expires ? hmOf(v.expires * 1000) : "";
    return { ...base, head: "Confirm this move?", line: `${v.when || ""}${v.when ? " · " : ""}can't be undone`,
      reason: (v.warnings || []).map(sentence).join(" "), note: until ? `Good until ${until}.` : "",
      buttons: ["cancel", "confirm"] };
  }
  const why = v.state === "failed" ? (v.reason || "The check didn't come back.") : (v.reason || "This check has expired.");
  if (again) return { ...base, head: "Not confirmed", reason: sentence(why), note: "Checked again below.", tone: "off" };
  return { ...base, head: "Not confirmed", reason: sentence(why), buttons: ["again"], tone: "off" };
}

// G3c: a queued window move's card. Like a move's until his tap; then it waits for the apply.
function queueCardView(card, v, done, nowS, again, base) {
  const raw = v?.text || card?.text || "";
  if (done?.state === "queued" || (v?.state === "applied" && v.code)) {
    return { ...base, head: isQueueCancel(raw) ? "Queue updated" : "Queued for the window",
      note: queuedText(done?.code || v.code, raw), tone: "ok" };
  }
  if (done?.state === "refused" || (v && ["refused", "needs_nick"].includes(v.state))) {
    const head = v?.code || done?.code ? "Not queued" : "Not allowed";
    return { ...base, head, reason: sentence(done?.reason || v?.reason || "The engine refused it."), tone: "no" };
  }
  if (done?.state === "cancelled" || v?.state === "cancelled") return { ...base, head: "Cancelled", tone: "off" };
  if (!v) return { ...base, head: "Queued move", note: "Not queued." };
  if (v.state === "checking") {
    return { ...base, head: "Checking", spin: true, note: "About a minute. You can keep chatting; the card lands here." };
  }
  if (v.state === "confirmed") return { ...base, head: "Queueing", spin: true, note: "About a minute." };
  if (v.state === "checked" && (!v.expires || nowS <= v.expires)) {
    const until = v.expires ? hmOf(v.expires * 1000) : "";
    return { ...base, head: isQueueCancel(raw) ? "Cancel this queued move?" : "Queue this window move?",
      line: v.when || "", reason: (v.warnings || []).map(sentence).join(" "),
      note: until ? `Good until ${until}.` : "", buttons: ["cancel", "confirm"] };
  }
  const why = v.state === "failed" ? (v.reason || "The check didn't come back.") : (v.reason || "This check has expired.");
  if (again) return { ...base, head: "Not queued", reason: sentence(why), note: "Checked again below.", tone: "off" };
  return { ...base, head: "Not queued", reason: sentence(why), buttons: ["again"], tone: "off" };
}

// The outcome to store once (an mdone turn), or null while it's still open.
export function outcomeOf(card, v) {
  if (!v) return null;
  if (isQueue(v.text || card.text)) {                      // G3c: stored once the apply settles it
    const text = v.text || card.text;
    if (v.state === "applied" && v.code) return { kind: "mdone", mid: card.mid, text, state: "queued", code: v.code, at: v.confirmed_ms };
    if (["refused", "needs_nick"].includes(v.state)) {
      return { kind: "mdone", mid: card.mid, text, state: "refused", code: v.code || null, reason: String(v.reason || "").slice(0, 600) };
    }
    if (v.state === "cancelled") return { kind: "mdone", mid: card.mid, text, state: "cancelled" };
    return null;
  }
  if (["needs_nick", "ruled_out"].includes(v.state) && v.code) {                    // D1
    return { kind: "mdone", mid: card.mid, text: v.text || card.text, state: v.state === "needs_nick" ? "notin" : "ruled_out",
      code: v.code, at: v.confirmed_ms, reason: String(v.reason || "").slice(0, 600) };
  }
  if (["confirmed", "applied"].includes(v.state) && v.code) {
    return { kind: "mdone", mid: card.mid, text: v.text || card.text, state: "confirmed", code: v.code, at: v.confirmed_ms };
  }
  if (v.state === "refused") return { kind: "mdone", mid: card.mid, text: v.text || card.text, state: "refused", reason: String(v.reason || "").slice(0, 600) };
  if (v.state === "cancelled") return { kind: "mdone", mid: card.mid, text: v.text || card.text, state: "cancelled" };
  return null;
}

// D1: is this ending news, beside the one the chat has (or null)? A confirmed move may still fail to go in, and one that
// didn't may be ruled in or out; every other ending is final.
export function newOutcome(had, out) {
  if (!out) return false;
  if (!had) return true;
  return out.kind === "mdone" && ["confirmed", "notin"].includes(had.state) && had.state !== out.state;
}

// The commissioner's card for a move waiting for his ruling (the Worker's rulings row): {head, text, why, note}.
export function rulingCardView(r) {
  return { head: `${r.manager}'s move didn't go in`, text: moveBody(r.text), why: sentence(r.reason || "The ledger refused it."),
    note: `GM #${r.code}, ${hmOf(r.confirmed_ms)}. Enter it yourself before you tap "It counts".${/(^|\s)\+/.test(moveBody(r.text)) ? " Until you rule, nobody else can claim him." : ""}` };
}

// What the GM sees of a move card in the history.
export function moveCardText(c) {
  const t = moveBody(c.text);
  if (isQueue(c.text)) {                                    // G3c
    if (c.kind === "move") return `[Proposed a queued window move: ${t}]`;
    if (c.state === "queued") return `[He queued it (GM #${c.code}): ${t}. The bot makes it at the window, checked again there; first come, first served]`;
    if (c.state === "refused") return `[Not queued (${t}): ${c.reason || ""}]`;
    return `[He cancelled the queued move ${t}]`;
  }
  if (c.kind === "move") return `[Proposed a move through the GM: ${t}]`;
  if (c.state === "confirmed") return `[He confirmed the move ${t}: GM #${c.code} at ${hmOf(c.at)} Pacific. It binds from then; Nick will post it in the group chat]`;
  if (c.state === "refused") return `[The engine refused the move ${t}: ${c.reason || ""}]`;
  if (c.state === "notin") return `[The move ${t} (GM #${c.code}) didn't go in: ${c.reason || ""} Nick is ruling on it]`;
  if (c.state === "ruled_out") return `[Nick ruled that the move ${t} (GM #${c.code}) doesn't count: ${c.reason || ""}]`;
  return `[He cancelled the move ${t}]`;
}
