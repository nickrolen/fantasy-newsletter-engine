// V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md; Nick 12-08, DESIGN_DECISIONS_2026-12-08 "V5"): each manager's
// TEAM STATUS (win-now / balanced / rebuild). "Each manager sets his own in his GM chat (a Save card); shown on the hub
// to everyone." The pure parts (src/index.js holds the routes):
//
//   THE READ    every manager's status is public: the cloud runs put it in the snapshot (team_status: {teams, advice}),
//               the cached block every GM shares. STATUS_RULES (in GENERAL) tells every GM how to use it.
//   THE WRITE   propose_status (STATUS_DEF), in EVERY manager's tool list (one cached prefix for the three who share
//               one), live whatever MOVES_LIVE says (a status is not a chat move). The model gives only the status:
//               the Worker writes the entry text from HIS SIGNED-IN SESSION ("Status: Hayden Rebuild"), never from
//               the model's text or the request body, so a GM can only ever set its own manager's team. A moves row
//               (kind "status", state "checked": no check job) waits for his Save; Save is GM4's receipt (a code and
//               this Worker's time) and GM4's apply (entry.yml with the id only -> run.yml -> gm_moves.apply_status ->
//               modules/team_status: his own team only, idempotent on the code). No group-chat post and no issue.
//               The card shows what the status does to Advice in the engine's words (the snapshot's
//               team_status.advice, team_status.advice_line: never a second copy here).

export const STATUS = "propose_status";
export const STATUS_VALID_S = 86400;            // a Save card waits a day (a status has no deadline)
export const LABEL = { win_now: "Win-now", balanced: "Balanced", rebuild: "Rebuild" };
const WORDS = { "win-now": "win_now", "win now": "win_now", winnow: "win_now", win_now: "win_now",
  balanced: "balanced", rebuild: "rebuild", rebuilding: "rebuild" };

export class StatusRefused extends Error {}

// The status the model asked for -> its key ("win_now" | "balanced" | "rebuild"). Words only: never a manager.
export function normStatus(input) {
  const w = typeof input?.status === "string" ? input.status.trim().toLowerCase().replace(/\s+/g, " ") : "";
  if (!w) throw new StatusRefused("no status given (Win-now, Balanced or Rebuild)");
  const k = WORDS[w];
  if (!k) throw new StatusRefused("a team status is Win-now, Balanced or Rebuild");
  return k;
}

// The entry text the engine applies (modules/team_status.text_for): his name comes from the session.
export function statusText(manager, key) {
  if (!LABEL[key]) throw new StatusRefused("a team status is Win-now, Balanced or Rebuild");
  return `Status: ${manager} ${LABEL[key]}`;
}

// The status key a row's text carries (the card's label): "Status: Hayden Rebuild" -> "rebuild".
export function statusOfText(text) {
  const m = /^Status: .+ (Win-now|Balanced|Rebuild)$/.exec(String(text || ""));
  return m ? Object.keys(LABEL).find((k) => LABEL[k] === m[1]) : null;
}

// What the status does to Advice, from the snapshot (the engine's words); "" when the snapshot hasn't got it yet.
export function adviceLine(snap, key) {
  const t = snap?.team_status?.advice?.[key];
  return typeof t === "string" ? t.slice(0, 400) : "";
}

// His current status in the snapshot: {status, label, set, day} or null.
export function currentOf(snap, manager) {
  const t = snap?.team_status?.teams?.[manager];
  return t && typeof t === "object" ? t : null;
}

export const STATUS_RULES = `Team status (every manager sets his own; all four are public):
- Each team's status (Win-now, Balanced or Rebuild; "Balanced (not set)" when he never set one) and what each does to the engine's Advice are in the snapshot's team_status (teams and advice). Quote them; the Advice options in the snapshot were priced under his status as it stood at that run (the hub's Advice card says "Priced for Rebuild").
- When he asks to set or change HIS team's status, use propose_status with the status alone. A card shows "Set your team status to Rebuild?" with what it changes; only his tap on Save sets it (about a minute), and Cancel drops it. Never say it's set until the card says so. It's one proposal: never in an answer that proposes anything else (a pricing or a move).
- You can only set your own manager's status. Never offer to set or change another manager's: his own GM does that.
- After it's saved, the hub shows it after that run; Advice is priced under it from the next run that prices Advice (the nightly).`;

export const STATUS_DEF = {
  name: STATUS,
  description: "Offer to set HIS OWN team's status (Win-now, Balanced or Rebuild; it changes how the engine's Advice "
    + "weighs this season against next and is shown to everyone on the hub). A card shows him the status and what it "
    + "changes, with Save and Cancel; only HIS tap on Save sets it (about a minute). Never say it's set before the card "
    + "says so. Only his own team: there is no way to set another manager's. One proposal an answer.",
  input_schema: { type: "object", properties: {
    status: { type: "string", enum: ["Win-now", "Balanced", "Rebuild"], description: "The status he asked for." } },
  required: ["status"] },
};

// What the tool tells the model once the card is on his screen.
export function proposedText(key, line) {
  return `The card is on his screen: "Set your team status to ${LABEL[key]}?"${line ? ` (${line})` : ""}. He taps Save `
    + "(it's set in about a minute) or Cancel. Never say it's set until the card says so. Say in a sentence what you offered.";
}
