// GP1 (claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md; the mock Nick approved 12-03): the pricing cards'
// pure parts. app.js draws them; test/gp1.test.js tests these.
//
// A card lives in the chat as an ASSISTANT turn whose text is CARD + JSON, encrypted like every turn:
//   propose   the GM's proposal (the confirm card): {pid, moves, when}
//   declined  he tapped Not now: {pid, moves}
//   result    the engine's numbers: {pid, job, moves, head, sub, rows, flags, summary}
//   refused   the engine refused it: {pid, job, moves, reason}
//   failed    it didn't come back: {pid, job, moves}
// The model can never write a card: the page drops CARD's first character (\u0001) from every answer it
// streams. A card goes back to the GM as plain text (cardText), never as its JSON.
// GM4: two more kinds, a move through the GM ("move") and how it ended ("mdone"): public/moves.js.
// GM5: two more, the commissioner's journal line ("journal") and how it ended ("jdone"): public/journal.js.

import { moveCardText } from "./moves.js";
import { journalCardText } from "./journal.js";

export const CARD = "\u0001gm-card:v1\n";
export const KINDS = ["propose", "declined", "result", "refused", "failed", "move", "mdone", "journal", "jdone"];
export const POLL_MS = 10000;                 // while a pricing runs
// the handoff's words; cap: his daily pricings (3)
export const failedText = (cap = 3) => `The pricing didn't come back. It didn't use one of your ${cap}.`;
export const refundText = (cap = 3) => `It didn't use one of your ${cap}.`;

export function cardTurn(card) { return CARD + JSON.stringify(card); }

export function parseCard(text) {
  if (typeof text !== "string" || !text.startsWith(CARD)) return null;
  try {
    const c = JSON.parse(text.slice(CARD.length));
    return c && typeof c === "object" && KINDS.includes(c.kind) ? c : null;
  } catch { return null; }
}

// What the GM sees of a card in the history.
export function cardText(c) {
  if (c.kind === "move" || c.kind === "mdone") return moveCardText(c);          // GM4
  if (c.kind === "journal" || c.kind === "jdone") return journalCardText(c);    // GM5
  const mv = String(c.moves || "");
  switch (c.kind) {
    case "propose": return `[Proposed a pricing: ${mv}]`;
    case "declined": return `[He chose not to price: ${mv}]`;
    case "result": return `[Engine price of ${mv}${c.sub ? `, ${c.sub}` : ""}]\n${String(c.summary || "").slice(0, 6000)}`;
    case "refused": return `[The engine refused to price ${mv}: ${c.reason || ""}]`;
    default: return `[The pricing of ${mv} didn't come back; it didn't use one of his pricings]`;
  }
}

// The moves as the card shows them: "+ Jalen Okoro" green, "− Marcus Vance" red, the rest plain.
// "Nick: +A -B; +C to IL claim" -> [{k:"add", t:"+ A"}, {k:"drop", t:"− B"}, {k:"sep"}, {k:"add", t:"+ C"}, {k:"word", t:"to IL"}, ...]
export function moveParts(moves) {
  const body = String(moves || "").replace(/^\s*[A-Za-z][A-Za-z .'-]*?\s*:\s*/, "");
  const out = [];
  body.split(";").map((s) => s.trim()).filter(Boolean).forEach((seg, i) => {
    if (i) out.push({ k: "sep", t: ";" });
    if (/^hold\b/i.test(seg)) { out.push({ k: "word", t: seg }); return; }   // S8: "hold X week 9" is one part
    const toks = seg.split(/(?=(?:^|\s)(?:IL[+-]|[+-]))/);
    for (let tok of toks) {
      tok = tok.trim();
      if (!tok) continue;
      let m;
      if ((m = /^IL\+\s*(.+)$/i.exec(tok))) out.push(...tail({ k: "il", t: `IL+ ${m[1]}` }));
      else if ((m = /^IL-\s*(.+)$/i.exec(tok))) out.push(...tail({ k: "il", t: `IL− ${m[1]}` }));
      else if ((m = /^\+\s*(.+)$/.exec(tok))) out.push(...tail({ k: "add", t: `+ ${m[1]}` }));
      else if ((m = /^-\s*(.+)$/.exec(tok))) out.push(...tail({ k: "drop", t: `− ${m[1]}` }));
      else out.push({ k: "word", t: tok });
    }
  });
  return out;
}
// The parts as the cards draw them: each with the text before it ("" first, "; " after a step's end,
// else " "). 12-03 live: the cards read "claim ; weeks 8-10"; now "claim; weeks 8-10".
export function partsLayout(moves) {
  const out = [];
  let gap = "";
  for (const x of moveParts(moves)) {
    if (x.k === "sep") { gap = "; "; continue; }
    out.push({ ...x, gap: out.length ? (gap || " ") : "" });
    gap = "";
  }
  return out;
}
export const partsLine = (moves) => partsLayout(moves).map((x) => x.gap + x.t).join("");

// "+ C to IL claim" -> "+ C", "to IL", "claim" (the words after a name); LC1: "claim week 9" stays one word
function tail(p) {
  const m = /^(.*?)(\s+to IL)?(\s+claim(?:\s+(?:week|wk)\s*\d{1,2})?)?$/i.exec(p.t);
  const out = [{ k: p.k, t: m[1] }];
  if (m[2]) out.push({ k: "word", t: m[2].trim() });
  if (m[3]) out.push({ k: "word", t: m[3].trim() });
  return out;
}

const MINUS = "−";
const pct = (x) => `${(100 * x).toFixed(1)}%`;
const signed = (x, dp = 1, unit = "%") => {
  const v = (unit === "%" ? 100 * x : x).toFixed(dp);
  const s = Number(v) > 0 ? `+${v}` : Number(v) < 0 ? `${MINUS}${v.slice(1)}` : v.replace("-", "");
  return s + (unit === "%" ? "%" : "");
};
const cls = (x) => (x > 0.0005 ? "up" : x < -0.0005 ? "dn" : "");

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
// "Mon 12-21" from an ISO day (the Worker's src/pricing.js md: the confirm card and the result card read alike)
export function md(iso) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(iso || ""));
  if (!m) return "";
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return `${DOW[d.getUTCDay()]} ${m[2]}-${m[3]}`;
}

// When, as the confirm card says it (whenLabel), from the result: the claim step's Monday and add week
// (LC1: a later claim's), else the move made now's ("Mon 12-14 window · week 8 add"). A result from an
// engine before LC1 has no "joins": "joins week 9" / "Monday window · week 8".
export function whenOfResult(j) {
  const steps = Array.isArray(j?.steps) ? j.steps : [];
  const hz = j?.horizon || {};
  const lastOf = (f) => [...steps].reverse().find(f);
  const claim = lastOf((s) => s.kind === "claim");
  const add = (s) => (Number.isInteger(s?.budget_week) ? ` · week ${s.budget_week} add` : "");
  if (claim || hz.kind === "chat") {
    const s = claim || lastOf((x) => x.kind === "chat");
    const joins = s?.joins ? md(s.joins) : s?.joins_week ? `week ${s.joins_week}` : "";
    return `Chat claim${joins ? ` · joins ${joins}` : ""}${add(s)}`;
  }
  const s = lastOf((x) => x.kind === "monday");
  if (s?.joins) return `${md(s.joins)} window${add(s)}`;
  return `Monday window${hz.first_week ? ` · week ${hz.first_week}` : ""}`;
}

// "7:42 AM" on the league clock
export function clock(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", hour: "numeric", minute: "2-digit" }).format(d);
}

// The result card, from gm_price.public's JSON (the one definition): the whole plan's per-week win
// chances and points against standing pat, the title (League Champion) and Playoff Champion odds, each
// drop's keep chance, the adds left, and the warnings (inside the noise; another team's Advice wants him).
// res: {verdict, summary, result, run, priced_at}. Every number is the engine's, formatted only.
export function resultCard(res, moves, pid = null, job = null) {
  const j = res?.result || {};
  const steps = Array.isArray(j.steps) ? j.steps : [];
  const total = j.total || {};
  const when = whenOfResult(j);
  const at = clock(res?.priced_at);
  const sub = `${when}${at ? ` · priced ${at}` : ""}${res?.run ? ` on ${res.run}` : ""}`;
  const rows = [];
  for (const w of total.weeks || []) {
    if (w.dwp === null || w.dwp === undefined) {
      rows.push([`Week ${w.week}`, "no matchup", ""]);
      continue;
    }
    rows.push([`Week ${w.week} win chance${w.opponent ? ` vs ${w.opponent}` : ""}`,
      `${pct(w.wp_before)} → ${pct(w.wp_after)}`, signed(w.dwp), cls(w.dwp)]);
    if (typeof w.dpts === "number" && Math.abs(w.dpts) >= 0.05) rows.push([`Week ${w.week} points`, "", signed(w.dpts, 1, "pts"), cls(w.dpts)]);
  }
  const o = total.odds || {};
  if (typeof o.title === "number") rows.push(["Title odds", "", signed(o.title), cls(o.title)]);
  if (typeof o.playoff === "number" && Math.abs(o.playoff) >= 0.0005) rows.push(["Playoff Champion odds", "", signed(o.playoff), cls(o.playoff)]);
  for (const s of steps) {
    const d = s.move?.drop;
    if (d && typeof s.drop_keep === "number") {
      const k = s.drop_keep > 0 && s.drop_keep < 0.005 ? "under 1%" : `${Math.round(100 * s.drop_keep)}%`;
      rows.push([`${d}'s keep chance`, "", k, ""]);
    }
  }
  // S8: each hold that changes the plan, with its window ("Paolo Banchero held in IL · Mon 12-21")
  for (const s of steps) {
    if (s.kind !== "hold" || !Array.isArray(s.hold) || !s.weeks) continue;
    rows.push([`${s.hold.join(", ")} held in IL`, s.joins ? md(s.joins) : "this window", "", ""]);
  }
  const moving = steps.filter((s) => s.kind !== "hold" && typeof s.adds_left_before === "number");
  if (moving.length) {
    const byWeek = new Map();
    for (const s of moving) {
      const b = byWeek.get(s.budget_week) || { before: s.adds_left_before, after: s.adds_left_after };
      b.after = s.adds_left_after;
      byWeek.set(s.budget_week, b);
    }
    for (const [w, b] of byWeek) rows.push([`Week ${w} adds left`, "", `${b.before} → ${b.after}`, ""]);
  }
  const flags = [];
  if (total.noise?.within === true) flags.push("Within the noise: not a real gain");
  for (const s of steps) {
    for (const [who] of s.also_wanted_by || []) {
      const add = s.move?.add;
      flags.push(`Also in ${who}'s Advice: he may take ${add ? add.split(" ").slice(-1)[0] : "him"} first`);
    }
  }
  return { kind: "result", pid, job, moves, head: "Engine price", sub, rows, flags: [...new Set(flags)].slice(0, 4),
    summary: String(res?.summary || "") };
}

// The engine's refusal, its own words without the grammar's list of forms.
export function refusalReason(summary) {
  const s = String(summary || "").split(/\n\s*\nAccepted forms:/)[0].trim();
  return s.replace(/`/g, "").slice(0, 600) || "The engine refused it.";
}

export function counterText(left, cap) { return `Pricings left today: ${left} of ${cap}`; }

// The model's text never carries a card (a card starts with \u0001).
export const clean = (s) => String(s || "").replace(/\u0001/g, "");
