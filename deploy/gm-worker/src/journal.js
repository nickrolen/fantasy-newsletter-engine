// GM5 (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md; design s.8 phase (c)): Nick's GM moves into the hub. The
// commissioner's strategy journal (config/GM_JOURNAL.md, his own notes) becomes a tool only HIS GM has. The pure parts
// (src/index.js holds the routes):
//
//   THE READ    the cloud runs push the journal (scripts/gm_snapshot.py --push -> POST /journal, the upload token) to
//               its OWN KV key, journalKey(<commissioner>), never into the snapshot (every GM's cached block is the
//               same snapshot). journalText() puts its newest entries (up to JOURNAL_PROMPT_CHARS) in the
//               commissioner's manager block, which is never cached; no other manager's prompt, no route's answer to
//               another manager and no log line ever carries it.
//   THE WRITE   propose_journal (JOURNAL_DEF), in the commissioner's tool list only, live whatever MOVES_LIVE says
//               (rule 17 doesn't govern his own notes). normJournal() checks the SHAPE only (one line, "Journal:",
//               characters a journal line can hold); the journal's only rule is the engine's gm_journal.parse, run at
//               the apply. The Worker stores a moves row (kind "journal", state "checked": no check job) and the
//               page shows the line with Cancel / Save; Save is GM4's receipt (a code and this Worker's time) and
//               GM4's apply (entry.yml -> run.yml; gm_moves.apply_journal writes "(GM #K7Q2)"). No group-chat post and
//               no Nick issue: the journal is private. Once applied (or refused) the row's text is blanked: the file
//               has the line, and his encrypted chat keeps the card.

export const JOURNAL = "propose_journal";
export const LINE_CHARS = 256;                  // a phone entry's limit (a GitHub issue title)
export const JOURNAL_PROMPT_CHARS = 3000;       // decision 2: the newest entries up to ~3,000 characters
export const JOURNAL_VALID_S = 86400;           // a Save card waits a day (a journal line has no deadline)
export const JOURNAL_MAX_LINES = 2000;          // a push
export const JOURNAL_LINE_MAX = 1000;           // one entry as the file writes it (the time, tag, text and id)
export const JOURNAL_BYTES = 400_000;           // a POST /journal body

export const journalKey = (m) => `journal:${m}`;

export class JournalRefused extends Error {}

const HEAD = /^\s*journal\s*:\s*/i;
const TEXT_RE = /^[\p{L}\p{M}\p{N}\p{P}\p{S}\p{Zs}]+$/u;

// The proposed line, as the apply will parse it: "Journal: <the rest, as written>". Shape only.
export function normJournal(line) {
  if (typeof line !== "string") throw new JournalRefused("no line given");
  const t = line.trim();
  if (!t) throw new JournalRefused("no line given");
  if (t.length > LINE_CHARS) throw new JournalRefused(`a journal line is limited to ${LINE_CHARS} characters`);
  if (/[\u0000-\u001f\u007f\u2028\u2029]/.test(t)) throw new JournalRefused("one entry, on one line");
  if (!HEAD.test(t)) throw new JournalRefused("a journal line starts \"Journal:\"");
  const rest = t.replace(HEAD, "");
  if (!rest) throw new JournalRefused("a journal entry with no text");
  if (!TEXT_RE.test(rest)) throw new JournalRefused("that line has characters a journal entry can't hold");
  return `Journal: ${rest}`;
}

// The pushed journal, checked: {lines: [string], built_at}. RAISES JournalRefused (never quoting a line).
export function checkPush(body) {
  const lines = body?.lines;
  if (!Array.isArray(lines) || lines.length > JOURNAL_MAX_LINES) throw new JournalRefused("bad journal lines");
  for (const l of lines) {
    if (typeof l !== "string" || !l || l.length > JOURNAL_LINE_MAX || /[\u0000-\u001f\u007f]/.test(l)) {
      throw new JournalRefused("bad journal lines");
    }
  }
  const built = typeof body.built_at === "string" && body.built_at.length <= 40 && !Number.isNaN(Date.parse(body.built_at))
    ? body.built_at : null;
  return { lines, built_at: built };
}

// The commissioner's block: his journal, newest first, capped (decision 2), with how many older entries exist.
export function journalText(manager, stored, cap = JOURNAL_PROMPT_CHARS) {
  const head = `${manager}'s journal (his own entries; quote it, never present your suggestion as his decision)`;
  if (!stored || !Array.isArray(stored.lines)) return `${head}: it hasn't reached you yet (it comes with the league's next run).`;
  if (!stored.lines.length) return `${head}: no entries yet.`;
  const out = [];
  let n = 0;
  for (const l of stored.lines) {
    if (out.length && n + l.length + 1 > cap) break;
    out.push(l);
    n += l.length + 1;
  }
  const older = stored.lines.length - out.length;
  return `${head}, newest first${stored.built_at ? ` (as of ${stored.built_at})` : ""}:\n${out.join("\n")}`
    + (older ? `\n(${older} older ${older === 1 ? "entry isn't" : "entries aren't"} shown here.)` : "");
}

// How his GM uses the journal (his block only; not cached, so the others' cached prefix stays shared).
export const JOURNAL_RULES = `His journal (only you, his GM, have it):
- It holds his own decisions, goals, trade talks and things to watch, newest first, each with its time and its id: (#12) is a phone entry, (GM #K7Q2) one he saved here. Read it before advising him and quote it. Never present your own suggestion as his decision: "you decided X" only when the journal or he says so; otherwise "I'd suggest X".
- When he asks you to journal something, or states a decision, goal, trade talk or something to watch that belongs on record, offer the exact line with propose_journal, in his words: "Journal: [decision] No Duren in his first few weeks back" (the tags: decision, goal, trade, watch, note; or none). A card shows him the line; only his tap on Save writes it (about a minute), and Cancel drops it. Never say it's saved until the card says so. It's one proposal: not in an answer that proposes a pricing or a move.
- Only the newest entries are shown to you; when he asks about an older one, say so.`;

export const JOURNAL_DEF = {
  name: JOURNAL,
  description: "Offer a line for his strategy journal (his own notes; only his GM has this). A card shows him the exact "
    + "line with Save and Cancel; only HIS tap on Save writes it (about a minute). Never say it's saved before the card "
    + "says so. One proposal an answer: never with a pricing or a move in the same answer.",
  input_schema: { type: "object", properties: {
    line: { type: "string", description: "The entry, one line, in his words: \"Journal: [decision] No Duren in his first "
      + "few weeks back\". The tag is optional: decision, goal, trade, watch or note." } },
  required: ["line"] },
};
