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
// G2: a trade's proposal is a "propose" card with trade: true; its result a "result" card with trade: the
// engine's card strings (gm_trade.public's "card": the Worker and the page format nothing of it).
// GM4: two more kinds, a move through the GM ("move") and how it ended ("mdone"): public/moves.js.
// GM5: two more, the commissioner's journal line ("journal") and how it ended ("jdone"): public/journal.js.
// T2: one more, a trade offer he received ("offer": {oid, from, trade}; its live state is the Worker's): public/offers.js.
// A trade "result" card may carry offer: <id> (his free re-price of that offer: no Send on it). V5 decision 13: a
// moves "result" card may carry status, the engine's team status line (gm_price.status_line), drawn under its table.
// GD1 (12-21): a moves "result" card carries grid (the engine's games grid with the move: gm_price's grid.view, the
// hub's own cells), and a trade's card grids (both teams', his first: gm_trade.card's "grids"); public/grid.js.
// GG1 (12-30): its week rows and grid are doing nothing, then only these moves (the engine's "only"); alts, the week rows
// as each choice of who goes changes them; note, the engine's line on the title odds.

import { moveCardText } from "./moves.js";
import { pctOf, signedPctOf, signed1, tenths, MINUS } from "./numfmt.js";
import { journalCardText } from "./journal.js";
import { statusCardText } from "./status.js";
import { offerCardText } from "./offers.js";
import { gridOf } from "./grid.js";

export const CARD = "\u0001gm-card:v1\n";
export const KINDS = ["propose", "declined", "result", "refused", "failed", "move", "mdone", "journal", "jdone", "status", "sdone",
  "offer"];   // V5, T2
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
  if (c.kind === "status" || c.kind === "sdone") return statusCardText(c);      // V5
  if (c.kind === "offer") return offerCardText(c);                              // T2
  const mv = String(c.moves || "");
  if (c.trade && c.kind === "propose") return `[Proposed a trade pricing: ${mv}]`;                        // G2
  if (c.trade && c.kind === "result") {
    const free = c.offer ? " (the offer he received, re-priced from his side, free)" : "";                  // T2
    return `[Engine price of the trade ${mv}${free}${c.sub ? `, ${c.sub}` : ""}]\n${String(c.summary || "").slice(0, 6000)}`;
  }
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
    if (/^without entry \d+$/i.test(seg)) { out.push({ k: "word", t: "in place of your old plan" }); return; }   // GM6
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

// DEC1: every number through public/numfmt.js (the GM's one format): one decimal
const pct = (x) => pctOf(x);
const signed = (x, dp = 1, unit = "%") => (unit === "%" ? signedPctOf(x) : signed1(x));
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
  if (claim || (hz.kind === "chat" && !lastOf((x) => x.kind === "activate"))) {
    const s = claim || lastOf((x) => x.kind === "chat");
    const joins = s?.joins ? md(s.joins) : s?.joins_week ? `week ${s.joins_week}` : "";
    return `Chat claim${joins ? ` · joins ${joins}` : ""}${add(s)}`;
  }
  const act = lastOf((x) => x.kind === "activate");                       // GM6
  if (act) return act.joins ? `${md(act.joins)} window` : "The next window";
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
  // E16: the week's starts are the grid's own count, the one drawn under the rows. The simulation's average (it counts the
  // games a player may miss) is a different number, so it is used, and named, only when there is no grid.
  const counted = new Map((Array.isArray(j.grid?.weeks) ? j.grid.weeks : [])
    .filter((w) => Array.isArray(w?.starts) && w.starts.length === 2 && w.starts.every(Number.isInteger)).map((w) => [Number(w.week), w.starts[1] - w.starts[0]]));
  // GG1: doing nothing, then only these moves (the engine's "only"); "total" is the plan with his injured players
  // activated, which the title odds keep. A result from before it has "total" alone
  const only = j.only && Array.isArray(j.only.weeks) ? j.only : null;
  const weekRows = (weeks, counted) => {
    const rows = [];
    for (const w of weeks) weekRow(rows, w, counted);
    return rows;
  };
  const weekRow = (rows, w, counted) => {
    if (w.dwp === null || w.dwp === undefined) {
      rows.push([`Week ${w.week}`, "no matchup", ""]);
      return;
    }
    // the change beside two numbers is the difference of the two as printed (Nick 12-24)
    const d = (tenths(100 * w.wp_after) - tenths(100 * w.wp_before)) / 1000;
    rows.push([`Week ${w.week} win chance${w.opponent ? ` vs ${w.opponent}` : ""}`,
      `${pct(w.wp_before)} → ${pct(w.wp_after)}`, signed(d), cls(d)]);
    if (typeof w.dpts === "number" && (only || Math.abs(w.dpts) >= 0.05)) rows.push([`Week ${w.week} points`, "", signed(w.dpts, 1, "pts"), cls(w.dpts)]);
    // Nick 12-09: the week's net starts gained or lost, under its points (the engine's number)
    const n = counted.get(Number(w.week));
    if (n !== undefined) rows.push([`Week ${w.week} starts`, "", n > 0 ? `+${n}` : n < 0 ? `${MINUS}${-n}` : "0", cls(n)]);
    else if (typeof w.dstarts === "number") rows.push([`Week ${w.week} average starts`, "", signed(w.dstarts, 1, "starts"), cls(Math.abs(w.dstarts) >= 0.05 ? w.dstarts : 0)]);
  };
  rows.push(...weekRows((only || total).weeks || [], counted));
  const o = total.odds || {};
  if (typeof o.title === "number") rows.push(["Title odds", "", signed(o.title), cls(o.title)]);
  if (typeof o.playoff === "number" && Math.abs(o.playoff) >= 0.0005) rows.push(["Playoff Champion odds", "", signed(o.playoff), cls(o.playoff)]);
  for (const s of steps) {
    const d = s.move?.drop;
    if (d && typeof s.drop_keep === "number") {
      const k = s.drop_keep > 0 && s.drop_keep < 0.0005 ? "under 0.1%" : pctOf(s.drop_keep);     // DEC1
      rows.push([`${d}'s keep chance`, "", k, ""]);
    }
  }
  // S8: each hold that changes the plan, with its window ("Paolo Banchero held in IL · Mon 12-21")
  for (const s of steps) {
    if (s.kind !== "hold" || !Array.isArray(s.hold) || !s.weeks) continue;
    rows.push([`${s.hold.join(", ")} held in IL`, s.joins ? md(s.joins) : "this window", "", ""]);
  }
  // GM6: an activation with the drop he named: no add used
  for (const s of steps) {
    if (s.kind !== "activate") continue;
    rows.push([`${s.activate} back from IL, ${s.drop} dropped`, s.joins ? md(s.joins) : "this window", "", ""]);
    if (typeof s.drop_keep === "number") {
      rows.push([`${s.drop}'s keep chance`, "", s.drop_keep > 0 && s.drop_keep < 0.0005 ? "under 0.1%" : pctOf(s.drop_keep), ""]);
    }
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
  if ((only || total).noise?.within === true) flags.push("Within the noise: not a real gain");
  for (const s of steps) {
    for (const [who] of s.also_wanted_by || []) {
      const add = s.move?.add;
      flags.push(`Also in ${who}'s Advice: he may take ${add ? add.split(" ").slice(-1)[0] : "him"} first`);
    }
  }
  // V5 decision 13 (Nick 12-10): his team status line, the engine's words (gm_price.status_line), only when he set one
  const status = typeof j.status_line === "string" ? j.status_line.slice(0, 300) : "";
  const grid = fitGrids([{ grid: gridOf(j.grid?.view) }].filter((g) => g.grid))[0]?.grid;     // GD1: his games grid with the move
  // GG1: the week rows (the first ones) as each other choice of who goes changes them: per state {row: [numbers, change, class]}
  const alts = grid?.alt && Array.isArray(only?.states) && only.states.length === grid.alt.states.length
    ? only.states.map((ws, k) => {
      const d = Object.entries(j.grid.view.states[k]?.delta || {}).filter(([, n]) => Number.isInteger(n));
      const got = weekRows(ws, new Map(d.map(([w, n]) => [Number(w), n])));
      return Object.fromEntries(got.map((r, i) => [i, r.slice(1)]).filter(([i, r]) => r.some((x, q) => x !== rows[i][q + 1])));
    }) : null;
  return { kind: "result", pid, job, moves, head: "Engine price", sub, rows, flags: [...new Set(flags)].slice(0, 4),
    summary: String(res?.summary || ""), ...(status ? { status } : {}), ...(grid ? { grid } : {}),
    ...(alts ? { alts } : {}),
    ...(only && typeof only.title_note === "string" ? { note: only.title_note.slice(0, 200) } : {}) };
}

// The engine's refusal, its own words without the grammar's list of forms.
export function refusalReason(summary) {
  const s = String(summary || "").split(/\n\s*\nAccepted forms:/)[0].trim();
  return s.replace(/`/g, "").slice(0, 600) || "The engine refused it.";
}

// "Pricing 2 of 3 on Thu 12-24": a card stays in the chat, so it names its day ("1 of 3 today" was on every one)
export const nthText = (c, cap) => (Number.isInteger(c?.n) ? `Pricing ${c.n} of ${Math.max(cap, c.n)}${md(c.day) ? ` on ${md(c.day)}` : ""}` : "");

export function counterText(left, cap) { return `Pricings left today: ${left} of ${cap}`; }

// The model's text never carries a card (a card starts with \u0001).
export const clean = (s) => String(s || "").replace(/\u0001/g, "");

// ---------------------------------------------------------------- G2: trades
// claude/HANDOFF_G2_TRADE_PRICING_2026-12-08.md; the mock Nick saw 12-08 (made-up teams).
const TRADE_HEAD = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+trades?\s+([A-Za-z][A-Za-z .'-]*?)\s*:\s*([\s\S]*)$/i;
export const isTradeText = (t) => TRADE_HEAD.test(String(t || ""));
export const TRADE_MINUTES = "a few minutes";          // ~2.5 min measured (12-08, 20,000 sims)

// The trade as the confirm card shows it: who gets what, then any drops.
// "Nick trade Benton: gives A, 2027 1st; gets 2027 1st (Benton); Benton drops C"
//   -> ["Nick gets 2027 1st (Benton)", "Benton gets A, 2027 1st", "Benton drops C"]
export function tradeSides(moves) {
  const h = TRADE_HEAD.exec(String(moves || ""));
  if (!h) return [];
  const a = h[1].trim(), b = h[2].trim();
  let gives = "", gets = "";
  const drops = [];
  for (const seg of h[3].split(";").map((x) => x.trim()).filter(Boolean)) {
    let m;
    if ((m = /^gives\s+(.+)$/i.exec(seg))) gives = m[1];
    else if ((m = /^gets\s+(.+)$/i.exec(seg))) gets = m[1];
    else drops.push(seg);
  }
  return [`${a} gets ${gets || "nothing"}`, `${b} gets ${gives || "nothing"}`, ...drops];
}

const str = (x, n = 300) => (typeof x === "string" ? x.slice(0, n) : "");
// The engine's card, kept to its strings (it is drawn with textContent only; this keeps a malformed result small).
function tradeCardOf(c) {
  if (!c || typeof c !== "object") return null;
  const arr = (x, n) => (Array.isArray(x) ? x.slice(0, n) : []);
  const cell = (x) => ({ v: str(x?.v, 60), d: str(x?.d, 30), dir: str(x?.dir, 6), noise: str(x?.noise, 10), sub: str(x?.sub, 40) });
  return {
    head: str(c.head, 60) || "Trade priced", from: str(c.from, 60), cols: arr(c.cols, 2).map((x) => str(x, 40)),
    sides: arr(c.sides, 2).map((x) => str(x)), drops: arr(c.drops, 8).map((x) => str(x)),   // G2b: drops, adds, ≈, waits
    rows: arr(c.rows, 16).map((r) => ({ k: str(r?.k, 20), label: str(r?.label, 80), cells: arr(r?.cells, 2).map(cell) })),
    picks: arr(c.picks, 8).map((p) => ({ h: str(p?.h, 80), sub: str(p?.sub, 120),
      bars: arr(p?.bars, 6).map((b) => ({ k: str(b?.k, 20), p: str(b?.p, 10), w: str(b?.w, 10), h: str(b?.h, 400) })) })),
    foot: arr(c.foot, 12).map((x) => str(x)),
    // GD1: both teams' games grids with the trade, his first (gm_trade.card's "grids")
    grids: fitGrids(arr(c.grids, 2).map((g) => ({ m: str(g?.m, 40), head: str(g?.head, 80), grid: gridOf(g) }))
      .filter((g) => g.grid)),
  };
}

// GD1: a card is stored in the chat whole (encrypted, LIMITS.ctChars on the Worker): two teams' grids over a 14-day
// week can run ~30 KB. Past GRID_CHARS the other team's day details go first (his own grid keeps every tap), then his.
export const GRID_CHARS = 30000;
export function fitGrids(gs) {
  const size = () => JSON.stringify(gs).length;
  // GG1: the other choices' day details first, then the grids' own as before
  for (let i = gs.length - 1; i >= 0 && size() > GRID_CHARS; i--) {
    const a = gs[i].grid.alt;
    if (a) { a.dd = []; for (const m of a.more) for (const c of m[2]) c[3] = -1; }
  }
  for (let i = gs.length - 1; i >= 0 && size() > GRID_CHARS; i--) {
    for (const w of gs[i].grid.weeks) for (const c of w.cells) c.dd = null;
  }
  return gs;
}

// The trade's result card, from gm_trade.public's JSON: the engine's own card strings (nothing formatted here),
// the priced-at clock, and the summary the GM reads.
// nth: which of his day's pricings it was, and the day (the Worker's jobView), for the card's last line.
export function tradeResultCard(res, moves, pid = null, job = null, offer = null, nth = null) {
  const t = tradeCardOf(res?.result?.card) || tradeCardOf({});
  const at = clock(res?.priced_at);
  return { kind: "result", trade: t, pid, job, moves, head: t.head, sub: `${t.from}${at ? ` · priced ${at}` : ""}`,
    summary: String(res?.summary || ""), ...(offer ? { offer } : {}),
    ...(Number.isInteger(nth?.n) && nth.n > 0 ? { n: nth.n, day: str(nth.day, 10) } : {}) };      // T2: his free re-price of that offer
}

// T2: an offer's card strings (the Worker's view carries the engine's card: card_partner or his re-price), kept to
// strings like a result's.
export const offerTable = (c) => (c && typeof c === "object" ? tradeCardOf(c) : null);
