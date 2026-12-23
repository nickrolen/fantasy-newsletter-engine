// GM6 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md s.1): the pure parts of a broken plan's card. app.js draws them at
// the top of his chat from /move_status's "plans" (his own only: the engine's re-check of his pending ledger entries);
// test/gm6.test.js tests these. A card is UI, never model text. Price puts the confirm card in his chat (Price it is still
// his second tap); "Ask me about it" fills the box, never sends.

const DAY_TIME = new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", weekday: "short", hour: "numeric", minute: "2-digit" });
export const askText = (p) => `My plan for ${p.day} doesn't work any more. What should I do?`;
export const VOID_LINE = "Until it's fixed, none of your group-chat moves for that window go through. Picked a new plan? Ask Nick to void this one.";

// p: the Worker's row -> {text, plan, note, stale, prices: [{label, moves, when}], ask}
export function planCardView(p) {
  const at = p?.stale ? new Date(p.as_of) : null;
  return { text: `${p.head}: ${p.why}`, plan: String(p.text || ""), note: VOID_LINE,
    stale: at && !Number.isNaN(at.getTime()) ? `Not checked again since ${DAY_TIME.format(at)}.` : "",
    prices: (Array.isArray(p.alternatives) ? p.alternatives : []).map((a) => ({ label: `Price: ${a.label}`, moves: a.price, when: a.when })),
    ask: askText(p) };
}
