// G3c (claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_2026-12-07.md): the commissioner's QUEUED WINDOW MOVES,
// his own tool as commissioner (not a league rule: Nick, 12-08). G3d: the bot makes them a few minutes after the
// window opens (the window's 12:01 AM run, before the nightly), and checks the add before the drop. Only his GM has the tool (Nick, 12-07: "Only Nick"). A queued move is a
// Monday WINDOW move (not a chat claim): the bot makes it at the next window, first come, first served; it uses the
// window week's adds, reserves nobody, and can be cancelled until the window opens. The pure parts (src/index.js
// holds the routes):
//
//   normQueue(comm, m, text)   his queued move in the grammar's SHAPE ("Nick queue: +A -B; if gone: +C", "Nick queue:
//                              +A to IL", "Nick queue cancel: Q3"); refused (QueueRefused) for anyone but the
//                              commissioner. THE ENGINE CHECKS EVERYTHING ELSE (GM4's check job: gm_moves.check ->
//                              move_ledger.make_queue); no league rule lives here (a source test pins it).
//   QUEUE_DEF                  propose_queue, in the commissioner's tool list only, live whatever MOVES_LIVE says
//   QUEUE_RULES / queueText    his block (never cached): how to use it, and his pending queue (pushed by the runs to
//                              its own KV key, queueKey(<commissioner>), beside his journal; never the snapshot)
//
// The flow is GM4's: propose_queue -> a moves row (kind "queue", state "checking") and ask.yml's check job with ONLY
// its id -> the Confirm card ("Queue this window move?") -> his Confirm: the receipt (a code and this Worker's time)
// and entry.yml's apply (gm_moves.apply_queue: the queue row, written through move_ledger.add_queue). No group-chat
// post and no issue (only a NEEDS NICK one): the queue is his private plan until the window. A queue row is never in
// any GM's pending list (it reserves nobody) and never a conflict for another manager's move.

export const QUEUE = "propose_queue";
export const QUEUE_CHARS = 300;
export const QUEUE_MAX_LINES = 60;              // a push
export const QUEUE_LINE_MAX = 400;
export const queueKey = (m) => `queue:${m}`;

export class QueueRefused extends Error {}

const HEAD = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+queue\s*:\s*([\s\S]*)$/i;                 // move_ledger.QUEUE_RE
const HEAD_CANCEL = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+queue\s+cancel\s*:\s*([\s\S]*)$/i;  // move_ledger.QUEUE_CANCEL_RE
const HEAD_ANY = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+(?:move|queue)\s*:\s*([\s\S]*)$/i;
const CANCEL_BARE = /^\s*cancel\s*:?\s*(Q\s*\d+)\s*$/i;
const BODY_RE = /^[\p{L}\p{M}0-9 .,'’+\-;:]+$/u;

// His queued move (or its cancel) as the check job will check it. The manager is the session's, never the model's.
export function normQueue(comm, m, text) {
  if (!comm || m !== comm) throw new QueueRefused("only the commissioner queues window moves");
  if (typeof text !== "string") throw new QueueRefused("no move given");
  let t = text.trim();
  if (!t) throw new QueueRefused("no move given");
  if (t.length > QUEUE_CHARS) throw new QueueRefused(`a queued move is limited to ${QUEUE_CHARS} characters`);
  if (/[\u0000-\u001f\u007f]/.test(t)) throw new QueueRefused("one move, on one line");
  let b;
  if ((b = HEAD_CANCEL.exec(t))) {
    if (b[1].trim().toLowerCase() !== m.toLowerCase()) throw new QueueRefused(`only ${m}'s own queue`);
    t = `cancel ${b[2].trim()}`;
  } else if ((b = HEAD.exec(t)) || (b = HEAD_ANY.exec(t))) {
    if (b[1].trim().toLowerCase() !== m.toLowerCase()) throw new QueueRefused(`only ${m}'s own queue`);
    t = b[2].trim();
  }
  const c = CANCEL_BARE.exec(t);
  if (c) return { kind: "queue", text: `${m} queue cancel: ${c[1].replace(/\s+/g, "").toUpperCase()}` };
  t = t.replace(/\s+/g, " ");
  if (!t || !BODY_RE.test(t) || !/^(?:\+|-|IL[+-])/i.test(t)) {
    throw new QueueRefused(`write it in the grammar ("+<add> -<drop>", "+<add> -<drop>; if gone: +<backup>", "IL+<player>", "cancel Q3")`);
  }
  return { kind: "queue", text: `${m} queue: ${t}` };
}

// The pushed queue (scripts/gm_snapshot.py --push, beside the journal): {lines: [string], built_at}. Never quoted in an error.
export function checkQueuePush(q) {
  const lines = q?.lines;
  if (!Array.isArray(lines) || lines.length > QUEUE_MAX_LINES) throw new QueueRefused("bad queue lines");
  for (const l of lines) {
    if (typeof l !== "string" || !l || l.length > QUEUE_LINE_MAX || /[\u0000-\u001f\u007f]/.test(l)) {
      throw new QueueRefused("bad queue lines");
    }
  }
  const built = typeof q.built_at === "string" && q.built_at.length <= 40 && !Number.isNaN(Date.parse(q.built_at))
    ? q.built_at : null;
  return { lines, built_at: built };
}

// His block: the queue as the last run saw it, then his queue receipts confirmed since (not yet in the ledger).
export function queueText(stored, recent = []) {
  const head = "His queued window moves (private: no other GM and not the hub; the bot makes them at the window)";
  let out;
  if (!stored || !Array.isArray(stored.lines)) out = `${head}: not pushed yet (it comes with the league's next run).`;
  else if (!stored.lines.length) out = `${head}: none queued${stored.built_at ? ` (as of ${stored.built_at})` : ""}.`;
  else out = `${head}${stored.built_at ? ` (as of ${stored.built_at})` : ""}:\n${stored.lines.join("\n")}`;
  if (recent.length) out += `\nConfirmed since, being written now: ${recent.join("; ")}`;
  return out;
}

export const QUEUE_RULES = `His queued window moves (only you, his GM, can queue them; he's the commissioner):
- A queued move is a Monday WINDOW move the bot makes for him at the next window (a few minutes after it opens at 12:01 AM Pacific, about 12:05, before the nightly run), not a chat claim. It uses the window week's adds, reserves nobody (another manager may add the player in Yahoo first: first come, first served), and can be cancelled until the window opens at 12:01 AM. It's checked now and again at the window.
- When he asks to queue one, use propose_queue in the ledger grammar with full names: "+Chet Holmgren -Marcus Smart", with one backup for the add written out in full if he wants one: "+Chet Holmgren -Marcus Smart; if gone: +Jalen Duren" (the bot adds the backup only if the first add can't be made; never both). Before it makes his queued drop the bot checks that the add or its backup can still be added: if both are gone, it doesn't make the drop. A stash ("+X to IL") can be queued, but a person makes it at the window. To cancel: "cancel Q3" (his queue below has the ids). A card shows him the move; only his tap queues it (about a minute). Never say it's queued until the card says so.
- It's one proposal: not in an answer that proposes a pricing, a move or a journal line. Chat claims still go through propose_move once moves are live.`;

export const QUEUE_DEF = {
  name: QUEUE,
  description: "Queue one of HIS window moves for the bot to make at the next Monday window (the commissioner's only). "
    + "The engine checks it (about a minute); a card shows him the move, and only HIS tap queues it. It's checked "
    + "again at the window. Also cancels a queued move before its window opens (\"cancel Q3\"). One proposal an answer.",
  input_schema: { type: "object", properties: {
    move: { type: "string", description: "The move in the ledger grammar, full player names: \"+Chet Holmgren -Marcus "
      + "Smart\", \"+Chet Holmgren -Marcus Smart; if gone: +Jalen Duren\" (one backup, for the add), \"-Marcus Smart\", "
      + "\"IL+Paolo Banchero\", \"+Chet Holmgren to IL\" (a person makes a stash), or \"cancel Q3\"." },
    why: { type: "string", description: "One sentence: what he asked for (for the record)." } },
  required: ["move", "why"] },
};
