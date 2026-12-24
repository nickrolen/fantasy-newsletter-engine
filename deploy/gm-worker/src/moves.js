// GM4 (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES rule 17; design s.10): moves
// through each manager's GM. The pure parts the Worker's move routes share (src/index.js holds the routes):
//
//   normMove(managers, m, text)    his move in the ledger grammar's SHAPE, his name in it ("Hayden move:
//                                  +A -B" / "Block: Hayden on the block A"); refused (MoveRefused) when it
//                                  names another manager or isn't the shape. THE ENGINE CHECKS EVERYTHING
//                                  ELSE (ask.yml's check job, modules/gm_moves.check): no league rule lives
//                                  here (a source test pins it).
//   addsOf(text)                   the names after "+" (as typed), for the on-the-spot "already claimed"
//   newCode()                      a receipt code: 4 characters, no 0/O or 1/I/L (move_ledger.GM_CODE_RE)
//   postLine(check, code, ms)      "Hayden: +Chet Holmgren to IL (claim, joins Mon 12-14) · GM #K7Q2 · 2:14 PM"
//                                  (= gm_moves.post_text: the issue title Nick pastes)
//   claimedText(r)                 "Chet Holmgren was claimed by Garrett at 2:14 PM (GM #K7Q2)"
//   pendingText(receipts)          every GM's "Pending moves (binding)" lines
//   checkDispatch / moveDispatch   GitHub's workflow_dispatch: ONLY the id (ask.yml kind check; entry.yml move)
//   MOVE_DEF                       the propose_move tool (constant text: the tools are in the cached prefix)
//
// The flow: the GM calls propose_move -> the Worker stores a check job (D1 moves) and dispatches ask.yml
// (kind check) with its id -> the runner GETs /move_job/<id> (the move and the pending receipts), runs the
// ledger's own checks in a dry run, POSTs /move_checked -> the page (polling /move_status) shows the
// Confirm card -> his tap POSTs /move_confirm: the receipt (code, the Worker's time: binding), the player
// reserved at once in every GM's context, entry.yml dispatched with the receipt's id -> the run applies it
// (claimed_at = the receipt's time), opens Nick's issue (the title is the post) and POSTs /move_applied.

export const MOVE = "propose_move";
export const CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";   // = move_ledger.GM_CODE_RE's class (pinned)
export const CODE_RE = /^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}$/;
export const MOVE_CHARS = 300;
export const WHY_CHARS = 400;
export const CHECK_TIMEOUT_S = 300;        // no check result 5 minutes after the proposal: failed ("Check again")
export const VALID_S = 900;                // a Confirm card: 15 minutes at most (the check may say sooner)
export const PENDING_DAYS = 14;            // receipts a check takes into account (older ones are in the ledger)
export const CLOSED_DAYS = 2;              // a card that ended stays on his page this long (D6: and its words no longer)
export const LIST_DAYS = 7;                // a needs-Nick receipt stays in every GM's pending list this long
export const REDISPATCH_S = 2700;          // a confirmed receipt with no callback 45 minutes on: dispatched again
export const MAX_DISPATCHES = 4;
export const RECEIPT_STATES = ["confirmed", "applied", "needs_nick"];

export class MoveRefused extends Error {}

const HEAD_MOVE = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+move\s*:\s*([\s\S]*)$/i;     // move_ledger.MOVE_RE
const HEAD_BLOCK = /^\s*block\s*:\s*([\s\S]*)$/i;                             // phone_entries.RE_BLOCK
const HEAD_ANY = /^\s*([A-Za-z][A-Za-z .'-]*?)\s*:\s*([\s\S]*)$/;
const BODY_RE = /^[\p{L}\p{M}0-9 .,'’+\-]+$/u;
// R2a: "looking for <what he wants>" (or "looking for clear"): a short line as he typed it, any printable
// characters but the tag brackets; its length and everything else are the engine's (trade_block.LOOK_MAX)
const LOOK_RE = /^looking for \S[^\u0000-\u001f\u007f<>]*$/iu;

// His move as the check job will check it. The manager is the session's, never the model's.
export function normMove(managers, m, text) {
  if (typeof text !== "string") throw new MoveRefused("no move given");
  let t = text.trim();
  if (!t) throw new MoveRefused("no move given");
  if (t.length > MOVE_CHARS) throw new MoveRefused(`a move is limited to ${MOVE_CHARS} characters`);
  if (/[\u0000-\u001f\u007f]/.test(t)) throw new MoveRefused("one move, on one line");
  const isMgr = (s) => managers.find((x) => x.toLowerCase() === String(s).trim().toLowerCase()) || null;
  let b;
  if ((b = HEAD_BLOCK.exec(t))) {
    const rest = b[1].trim();
    const who = managers.find((x) => rest.toLowerCase().startsWith(x.toLowerCase() + " ")) || null;
    if (!who) throw new MoveRefused(`a trade-block change starts "Block: ${m} ..."`);
    if (who !== m) throw new MoveRefused(`only ${m}'s own trade block can be changed here`);
    const body = rest.slice(who.length).trim().replace(/\s+/g, " ");
    if (!body || !(BODY_RE.test(body) || LOOK_RE.test(body))) throw new MoveRefused("that isn't the trade block's grammar");
    return { kind: "block", text: `Block: ${m} ${body}` };
  }
  if ((b = HEAD_MOVE.exec(t))) {
    if (isMgr(b[1]) !== m) throw new MoveRefused(`only ${m}'s own moves can be made here`);
    t = b[2].trim();
  } else if ((b = HEAD_ANY.exec(t))) {
    if (isMgr(b[1]) && isMgr(b[1]) !== m) throw new MoveRefused(`only ${m}'s own moves can be made here`);
    if (/^trade$/i.test(b[1].trim())) throw new MoveRefused("trades don't go through the GM yet");
    if (isMgr(b[1]) === m) t = b[2].trim();
    else throw new MoveRefused(`write the move in the ledger grammar ("+<add> -<drop>", "+<add> to IL", "IL+<player>")`);
  }
  t = t.replace(/\s+/g, " ");
  if (!t || !BODY_RE.test(t) || !/^(?:\+|-|IL[+-])/i.test(t)) {
    throw new MoveRefused(`write the move in the ledger grammar ("+<add> -<drop>", "+<add> to IL", "IL+<player>")`);
  }
  return { kind: "move", text: `${m} move: ${t}` };
}

// "+A -B IL+C" -> ["A"]; "+A to IL" -> ["A"] (as typed: the on-the-spot check is an exact name match only)
export function addsOf(text) {
  const body = String(text || "").replace(HEAD_MOVE, "$2");
  const out = [];
  for (const tok of body.split(/(?=(?:^|\s)(?:IL[+-]|[+-])(?=\S))/)) {
    const s = tok.trim();
    if (/^\+/.test(s)) out.push(s.slice(1).replace(/\s+to\s+IL\s*$/i, "").trim());
  }
  return out.filter(Boolean);
}

export function newCode() {
  const a = crypto.getRandomValues(new Uint8Array(4));
  let c = "";
  for (const x of a) c += CODE_ALPHABET[x % CODE_ALPHABET.length];
  return c;
}

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
// "2:14 PM" and "Wed 12-09" on the league clock
export function hm(ms) {
  return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", hour: "numeric", minute: "2-digit" })
    .format(new Date(ms));
}
export function dayLabel(ms) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", weekday: "short",
    month: "2-digit", day: "2-digit" }).formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  return `${p.weekday} ${p.month}-${p.day}`;
}

export function checkOf(row) {
  try { return JSON.parse(row?.check_json || "null") || {}; } catch { return {}; }
}

// The group-chat post (Nick's issue title; modules/gm_moves.post_text writes the same line).
export function postLine(check, code, ms) {
  const body = check?.post_body || "";
  return `${body} · GM #${code} · ${hm(ms)}`;
}

// "Chet Holmgren was claimed by Garrett at 2:14 PM (GM #K7Q2)" (player: the name the two moves share)
export function claimedText(r, player = null) {
  const c = checkOf(r);
  const who = player || (c.adds || [])[0] || "He";
  const verb = (c.adds || []).includes(who) ? "claimed" : "moved";
  return `${who} was ${verb} by ${r.manager} at ${hm(r.confirmed_ms)} (GM #${r.code})`;
}

// Every GM's context: the receipts not yet in a snapshot, binding from their times (rule 17). m: whose GM reads it: one of
// his own that the ledger refused says why (D1).
export function pendingText(rows, m = null) {
  if (!rows.length) return "";
  const lines = rows.map((r) => `- ${postLine(checkOf(r), r.code, r.confirmed_ms)} (${dayLabel(r.confirmed_ms)})`
    + (r.state === "needs_nick" ? `; it didn't go in${r.manager === m && r.reason ? ` (${r.reason})` : ""}: Nick is ruling on it` : ""));
  return "Pending moves (binding from their receipt times; confirmed through the GMs since the snapshot's run, "
    + "and not in the snapshot yet):\n" + lines.join("\n");
}

function dispatch(env, workflow, inputs) {
  const repo = env.GITHUB_REPO || "nickrolen/newsletter-state";
  return {
    url: `https://api.github.com/repos/${repo}/actions/workflows/${workflow}/dispatches`,
    init: {
      method: "POST",
      headers: { Authorization: `Bearer ${env.GITHUB_DISPATCH_TOKEN}`, Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "gm-chat-worker", "Content-Type": "application/json" },
      body: JSON.stringify({ ref: env.GITHUB_REF || "main", inputs }),
    },
  };
}
// ask.yml's check job: the id and the kind, never the move
export const checkDispatch = (env, id) => dispatch(env, env.GITHUB_WORKFLOW || "ask.yml", { job: id, kind: "check" });
// entry.yml's gm-move job: the receipt's id, never the move
export const moveDispatch = (env, id) => dispatch(env, env.GITHUB_MOVE_WORKFLOW || "entry.yml", { move: id });

export const MOVE_DEF = {
  name: MOVE,
  description: "Start a move he asked you to make (a chat claim, a drop, \"+X to IL\", a next-window IL plan, or a "
    + "change to his own trade block). The engine checks it with the league's rules (about a minute); then a "
    + "Confirm card appears on his screen, and only HIS tap on Confirm records it (binding from that moment). "
    + "One move a proposal; a claim with its drop is one move. Never for trades, contingencies, Monday window "
    + "moves (Yahoo) or injury and rest entries.",
  input_schema: { type: "object", properties: {
    move: { type: "string", description: "The move in the ledger grammar, full player names: \"+Chet Holmgren -Marcus Smart\", "
      + "\"+Chet Holmgren to IL\" (an injured free agent straight into an open IL slot, no drop), \"+Chet Holmgren "
      + "IL+Paolo Banchero\" (the claim joins and Banchero goes to an open IL slot at the window), \"-Marcus Smart\" "
      + "(a drop on its own), \"IL+Paolo Banchero\" or \"IL-Paolo Banchero -Marcus Smart\" (next window's IL plan), "
      + "or \"Block: <his name> on the block X\" / \"untouchable X\" / \"remove X\" / \"buying\" / \"selling\" / "
      + "\"neutral\" / \"looking for <what he wants, in his words, at most 80 characters>\" / \"looking for clear\" / "
      + "\"clear\" for his trade block." },
    why: { type: "string", description: "One sentence: what he asked for (for the record)." } },
  required: ["move", "why"] },
};
