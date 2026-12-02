// The turns the chat page sends with a question (review 12-02: long answers
// made every question "Too large"): the last 20, each cut to the Worker's
// per-turn limit, then the oldest dropped until the whole body fits well
// under the Worker's 120,000-byte limit. A pure function: test/page.test.js.

export const SEND_TURNS = 20;        // the Worker keeps the last 20 too (LIMITS.historyTurns)
export const TURN_CHARS = 8000;      // LIMITS.turnChars: a longer turn is cut there anyway
export const SEND_BYTES = 100000;    // LIMITS.bodyBytes is 120,000

export function fitTurns(all, message, manager = "", token = "x".repeat(64)) {
  const enc = new TextEncoder();
  const out = all.slice(-SEND_TURNS).map((t) => ({ role: t.role, text: String(t.text).slice(0, TURN_CHARS) }));
  const size = () => enc.encode(JSON.stringify({ manager, token, turns: out, message })).length;
  while (out.length && size() > SEND_BYTES) out.shift();
  return out;
}
