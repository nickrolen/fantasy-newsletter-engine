// BT1 (claude/HANDOFF_BT1_BETS_2026-12-17.md): THE SHARED PURE CORE of the bets, used by the page (the bet slip, the cards)
// and by the Worker (src/bets.js imports it: one definition of the arithmetic, the markets' keys, the own-team rule and
// the words a bet is written in). The engine's twin is modules/bets.py; tests pin both to the same cents. No DOM here.
// Every number a bet carries comes from the snapshot's "bets" (modules/bets.markets_part), never from the page.

export const BET_ID_RE = /^[A-Za-z0-9_-]{22}$/;      // 16 random bytes, base64url (the chats' id rule)
export const OPEN_STATES = ["open", "confirming"];
export const OPEN = "('open', 'confirming')";
export const LIST_DAYS = 14;              // a closed proposal stays on the two pages for two weeks
export const GM_DAYS = 7;                 // ... in the two GMs' blocks, a week
export const ODDS_MAX = 10000;
export const EVEN = 100;
export const CUSTOM_TEXT_MAX = 200;
export const POLL_MS = 60000;             // the page's poll while a proposal of his is open
export const OFF_TEXT = "Bets aren't on yet: the commissioner turns them on.";
export const MINUS = "\u2212";
import { num1 } from "./numfmt.js";

export class BetRefused extends Error {}


// ------------------------------------------------------------------ money (cents; modules/bets.py is the same)

export function checkOdds(o) {
  if (!Number.isInteger(o) || Math.abs(o) < 100 || Math.abs(o) > ODDS_MAX) {
    throw new BetRefused(`odds are whole numbers from 100 to ${ODDS_MAX} either way (like -140 or +120)`);
  }
  return o;
}

// What a side with these American odds wins on this stake, in cents, half up (bets.to_win_cents).
export function toWinCents(stakeCents, odds) {
  if (!Number.isInteger(stakeCents) || stakeCents <= 0) throw new BetRefused("a stake is a positive number of cents");
  const o = checkOdds(odds);
  if (o < 0) return Math.floor((stakeCents * 100 * 2 + -o) / (2 * -o));
  return Math.floor((stakeCents * o * 2 + 100) / 200);
}

export function sidesCents(stakeCents, odds) {
  const w = toWinCents(stakeCents, odds);
  return { proposer: { risk: stakeCents, win: w }, accepter: { risk: w, win: stakeCents } };
}

// THE CAP (Nick 12-23): the most EITHER side can lose on a bet. The proposer risks his stake; the accepter risks what it
// would win. RAISES BetRefused. Checked at the slip and the send (checkProposal), the accept and the confirm (the Worker, at
// the number then), and the settle (modules/bets.recheck).
export function maxStake(odds, cap) {                     // whole dollars; 0: even $1 is too much
  for (let s = cap; s >= 1; s--) if (toWinCents(s * 100, odds) <= cap * 100) return s;
  return 0;
}
export function checkRisk(stakeCents, odds, capDollars) {
  const cap = Number(capDollars);
  if (!Number.isInteger(cap) || cap < 1) throw new BetRefused("the league snapshot doesn't carry the cap yet");
  const win = toWinCents(stakeCents, odds);
  if (stakeCents <= cap * 100 && win <= cap * 100) return;
  const most = maxStake(odds, cap);
  throw new BetRefused(`At ${oddsText(odds)} the other side would risk ${usd(win)}, and neither of you can lose more than $${cap}. `
    + (most ? `The most you can bet is $${most}.` : "Even $1 is too much at these odds."));
}

export function usd(cents, sign = false) {
  const c = Math.trunc(Number(cents) || 0);
  const a = Math.abs(c);
  const t = `$${Math.floor(a / 100).toLocaleString("en-US")}.${String(a % 100).padStart(2, "0")}`;
  if (!sign) return (c < 0 ? MINUS : "") + t;
  return c > 0 ? `+${t}` : c < 0 ? `${MINUS}${t}` : t;
}

export function oddsText(o) {
  return o > 0 ? `+${o}` : `${MINUS}${-o}`;
}

export const numText = (v) => num1(v);           // DEC1: a line's spread or total, one decimal ("3,330.0")
export function lineText(v) {
  const x = Number(v);
  return `${x > 0 ? "+" : x < 0 ? MINUS : ""}${numText(Math.abs(x))}`;
}

// ------------------------------------------------------------------ the league clock (Pacific)

const PAC = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit",
  day: "2-digit" });
export function pacificDay(ms) { return PAC.format(new Date(ms)); }
const HM = new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", hour: "numeric", minute: "2-digit" });
export function clockText(iso) {
  const t = Date.parse(iso);
  return Number.isFinite(t) ? HM.format(new Date(t)) : "";
}
// The first instant of the day after `isoDay`, Pacific, in unix seconds.
export function dayEndSec(isoDay) {
  const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(String(isoDay || ""));
  if (!m) throw new BetRefused("not a day");
  const next = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] + 1));
  const want = next.toISOString().slice(0, 10);
  for (const h of [8, 7]) {
    const t = Date.UTC(next.getUTCFullYear(), next.getUTCMonth(), next.getUTCDate(), h);
    if (pacificDay(t) === want && pacificDay(t - 1000) !== want) return t / 1000;
  }
  throw new BetRefused("the league clock couldn't place that day");
}

// Are bets open now? {open, why, until (ISO first tip, or null: no games today)} from the snapshot's markets.
export function hoursOf(bm, nowMs = Date.now()) {
  if (!bm || typeof bm !== "object" || !bm.today) {
    return { open: false, why: "Bets open once the night's run is in (after 12:01 AM).", until: null };
  }
  if (bm.today !== pacificDay(nowMs)) {
    return { open: false, why: "Bets are closed until the night's run is in: they reopen after 12:01 AM.", until: null };
  }
  const tip = bm.first_tip ? Date.parse(bm.first_tip) : null;
  if (tip !== null && Number.isFinite(tip) && nowMs >= tip) {
    return { open: false, why: "Bets are closed while games are on: they reopen after 12:01 AM.", until: bm.first_tip };
  }
  return { open: true, why: "", until: bm.first_tip || null };
}

// ------------------------------------------------------------------ markets

export const SIDES = { moneyline: ["a", "b"], spread: ["a", "b"], total: ["over", "under"], season: ["yes", "no"],
  custom: ["proposer"] };
const SEASON_LABEL = { title: "League Champion", playoff: "Playoff Champion", cup: "Cup winner" };
const NAME_RE = /^[A-Za-z][A-Za-z0-9 _.-]{0,31}$/;

export function kindOf(mk) {
  if (mk?.k === "m") return mk.kind;
  if (mk?.k === "s") return "season";
  if (mk?.k === "c") return "custom";
  throw new BetRefused("not a market");
}
export function otherSide(kind, side) {
  const s = SIDES[kind];
  if (!s) throw new BetRefused("not a market");
  if (s.length === 1) return "accepter";
  if (!s.includes(side)) throw new BetRefused(`that market has no side "${side}"`);
  return side === s[0] ? s[1] : s[0];
}

// The market's key: "m:<week>:<a|b sorted>:<kind>", "s:<market>:<manager>", "c".
export function keyOf(mk) {
  if (mk.k === "m") return `m:${mk.week}:${mk.id}:${mk.kind}`;
  if (mk.k === "s") return `s:${mk.id}:${mk.m}`;
  return "c";
}

// A market from the snapshot's markets by its key: {market, kind, sides: {side: {line, odds}}, open, why, ends}.
// RAISES BetRefused for a key the snapshot doesn't carry.
export function marketOf(bm, key) {
  const k = String(key || "");
  if (k === "c") return { market: { k: "c" }, kind: "custom", sides: { proposer: { line: null, odds: null } }, open: true, why: "" };
  let m = /^m:(\d{1,2}):([A-Za-z0-9 _.|-]{3,70}):(moneyline|spread|total)$/.exec(k);
  if (m) {
    const mu = (bm?.matchups || []).find((x) => String(x.week) === m[1] && x.id === m[2]);
    if (!mu) throw new BetRefused("that matchup isn't on this week's lines");
    const kind = m[3];
    const market = { k: "m", week: Number(mu.week), id: mu.id, a: mu.a, b: mu.b, kind };
    const sides = kind === "moneyline" ? { a: { line: null, odds: mu.ml.a }, b: { line: null, odds: mu.ml.b } }
      : kind === "spread" ? { a: { line: mu.spread.a, odds: EVEN }, b: { line: mu.spread.b, odds: EVEN } }
        : { over: { line: mu.total, odds: EVEN }, under: { line: mu.total, odds: EVEN } };
    return { market, kind, sides, open: !!mu.open, why: mu.open ? "" : (mu.why || "this matchup isn't offered"),
      win: mu.win };
  }
  m = /^s:(title|playoff|cup):([A-Za-z][A-Za-z0-9 _.-]{0,31})$/.exec(k);
  if (m) {
    const sm = (bm?.season || []).find((x) => x.id === m[1]);
    const sd = sm && (sm.sides || []).find((x) => x.m === m[2]);
    if (!sd) throw new BetRefused("that season market isn't priced right now");
    return { market: { k: "s", id: sm.id, m: sd.m }, kind: "season", ends: sm.ends, label: sm.label, chance: sd.chance,
      sides: { yes: { line: null, odds: sd.yes }, no: { line: null, odds: sd.no } },
      open: !!sd.open, why: sd.open ? "" : "decided: his chance is past 99.9% either way" };
  }
  throw new BetRefused("not a market");
}

// The one integrity rule: would m on side be betting against his own team? (modules/bets.against)
export function against(m, mk, side) {
  const kind = kindOf(mk);
  if (kind === "moneyline" || kind === "spread") return (m === mk.a && side === "b") || (m === mk.b && side === "a");
  if (kind === "total") return (m === mk.a || m === mk.b) && side === "under";
  if (kind === "season") return mk.m === m && side === "no";
  return false;
}

// The side in words (modules/bets.describe, the same words).
export function describe(mk, side, line = null) {
  const kind = kindOf(mk);
  if (kind === "moneyline") { const [w, o] = side === "a" ? [mk.a, mk.b] : [mk.b, mk.a]; return `${w} to beat ${o}`; }
  if (kind === "spread") return `${side === "a" ? mk.a : mk.b} ${lineText(line)}`;
  if (kind === "total") return `${side === "over" ? "Over" : "Under"} ${numText(line)}`;
  if (kind === "season") {
    if (mk.id === "cup") return `${mk.m} ${side === "yes" ? "to win" : "not to win"} the Cup`;
    return `${mk.m} ${side === "yes" ? "to be" : "not to be"} ${SEASON_LABEL[mk.id] || mk.id}`;
  }
  return String(mk.text || "");
}
export function marketName(mk) {
  const kind = kindOf(mk);
  if (kind === "custom") return "Custom bet";
  if (kind === "season") return SEASON_LABEL[mk.id] || mk.id;
  return `Week ${mk.week} · ${mk.a} v ${mk.b} · ${kind === "moneyline" ? "Moneyline" : kind === "spread" ? "Spread" : "Total"}`;
}

// When a proposal on this market expires (unix seconds): today's first tip (end of today with no games) for a matchup,
// the market's end (that day's end) for a season market, custom_days for a custom bet.
export function expiryOf(bm, kind, mo, nowMs = Date.now()) {
  if (kind === "custom") {
    const d = Number(bm?.custom_days);
    if (!Number.isInteger(d) || d < 1) throw new BetRefused("the league snapshot doesn't carry the custom bets' days yet");
    return Math.floor(nowMs / 1000) + d * 86400;
  }
  if (kind === "season") return dayEndSec(mo.ends);
  if (bm.first_tip) return Math.floor(Date.parse(bm.first_tip) / 1000);
  return dayEndSec(bm.today);
}

// A proposal, checked (the Worker's propose and counter routes, and the GM's propose_bet): {mkey, market, side, line,
// odds, custom, stake_cents, receiver, text}. Everything priced comes from the snapshot's markets.
export function checkProposal(bm, managers, m, input, { forSlip = false } = {}) {
  const mo = marketOf(bm, input.market);
  if (!mo.open) throw new BetRefused(mo.why || "that market isn't offered");
  if (mo.kind === "season" && pacificDay(Date.now()) > mo.ends) throw new BetRefused("that season market has ended");
  const side = mo.kind === "custom" ? "proposer" : String(input.side || "");
  if (!SIDES[mo.kind].includes(side)) throw new BetRefused("pick a side");
  const market = { ...mo.market };
  if (typeof bm?.league_season === "string") market.season = bm.league_season;     // the engine settles and nets one season's bets
  let text = null;
  if (mo.kind === "custom") {
    text = String(input.text || "").replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
    if (text.length < 5) throw new BetRefused("write the bet in a few words");
    if (text.length > CUSTOM_TEXT_MAX) throw new BetRefused(`a custom bet is ${CUSTOM_TEXT_MAX} characters at most`);
    market.text = text;
  }
  const custom = input.custom_odds !== undefined && input.custom_odds !== null && input.custom_odds !== "";
  if (mo.kind === "custom" && !custom) throw new BetRefused("a custom bet needs its odds (both of you agree on them)");
  let odds = custom ? Number(input.custom_odds) : mo.sides[side].odds;
  if (custom) checkOdds(odds);
  else if (!Number.isInteger(odds)) throw new BetRefused("that side isn't priced right now");
  const line = mo.sides[side].line ?? null;
  if (mo.kind !== "custom" && against(m, market, side)) throw new BetRefused("You can't bet against your own team.");
  const cap = Number(bm?.cap_dollars);
  if (!Number.isInteger(cap) || cap < 1) throw new BetRefused("the league snapshot doesn't carry the cap yet");
  const stake = Number(input.stake);
  if (!forSlip || input.stake !== undefined) {
    if (!Number.isInteger(stake) || stake < 1) throw new BetRefused("the stake is whole dollars");
    if (stake > cap) throw new BetRefused(`Up to $${cap} a bet.`);
    checkRisk(stake * 100, odds, cap);                    // the other side's risk too
  }
  let receiver = input.to === undefined || input.to === null || input.to === "" || input.to === "anyone" ? null : String(input.to);
  if (receiver !== null) {
    if (!managers.includes(receiver)) throw new BetRefused("offer it to anyone, or to one of the league's managers");
    if (receiver === m) throw new BetRefused("you can't offer a bet to yourself");
    if (mo.kind !== "custom" && against(receiver, market, otherSide(mo.kind, side))) {
      throw new BetRefused(`${receiver} would be betting against his own team: offer it to someone else`);
    }
  }
  if (!managers.some((x) => x !== m && (mo.kind === "custom" || !against(x, market, otherSide(mo.kind, side))))) {
    throw new BetRefused("nobody can take the other side of that one");
  }
  return { mkey: keyOf(market), market, kind: mo.kind, side, line, odds, custom: custom ? 1 : 0,
    stake_cents: Number.isInteger(stake) && stake > 0 ? stake * 100 : null, receiver, text };
}

// The line now for a row's side: {line, odds, run} or null (the market's gone or closed). Custom odds never move.
export function lineNow(bm, row) {
  if (row.custom_odds) return { line: row.line, odds: row.odds, run: row.priced_run };
  let mo;
  try { mo = marketOf(bm, row.mkey); } catch { return null; }
  if (!mo.open) return null;
  const s = mo.sides[row.side];
  if (!s || !Number.isInteger(s.odds)) return null;
  return { line: s.line ?? null, odds: s.odds, run: bm.run || null };
}
export const moved = (row, now) => !!now && (Number(now.odds) !== Number(row.odds)
  || (row.line !== null && row.line !== undefined && Number(now.line) !== Number(row.line)));

// D14: the same number (a moneyline and a season market have no line)
export const sameNumber = (a, b) => Number(a.odds) === Number(b.odds)
  && (b.line === null || b.line === undefined ? true : Number(a.line) === Number(b.line));
// Did the number move against the side that accepted? He'd risk more on the same stake, or his spread or total is worse.
// from / to: the proposer's side's {line, odds}.
export function worseForAccepter(kind, side, stakeCents, from, to) {
  if (toWinCents(stakeCents, to.odds) > toWinCents(stakeCents, from.odds)) return true;
  if (kind === "spread") return Number(to.line) > Number(from.line);
  if (kind === "total") return side === "over" ? Number(to.line) < Number(from.line) : Number(to.line) > Number(from.line);
  return false;
}

// ------------------------------------------------------------------ who sees what

// Can manager m see this row? Matched and settled: everyone. Open or confirming: the two (a proposal to one manager),
// or all four (to anyone). Closed without a match: the two (an anyone proposal's: its proposer and its accepter).
export function visibleTo(r, m) {
  if (r.state === "matched" || r.state === "settled") return true;
  if (r.proposer === m || r.receiver === m || r.accepter === m) return true;
  return OPEN_STATES.includes(r.state) && r.receiver === null;
}

const parse = (t) => { if (!t) return null; try { return JSON.parse(t); } catch { return null; } };
const declinedBy = (r) => { const d = parse(r.declined_by); return Array.isArray(d) ? d : []; };

// The page's view of one row, for manager m: everything a card needs, never more than he may see.
export function betView(r, m, bm = null, nowMs = Date.now(), { commissioner = null } = {}) {
  const mk = parse(r.market) || {};
  const kind = (() => { try { return kindOf(mk); } catch { return "custom"; } })();
  const mine = r.proposer === m;
  const isAccepter = r.accepter === m;
  const now = OPEN_STATES.includes(r.state) ? lineNow(bm, r) : null;
  const mv = r.state === "open" && now && moved(r, now) ? now : null;
  const side = r.side;
  const oSide = (() => { try { return otherSide(kind, side); } catch { return null; } })();
  const cents = sidesCents(r.stake_cents, r.odds);
  const v = { id: r.id, mkey: r.mkey, kind, market: mk, name: marketName(mk), state: r.state, mine, from: r.proposer,
    to: r.receiver, accepter: r.accepter || null, side, other: oSide, line: r.line, odds: r.odds, custom: !!r.custom_odds,
    stake_cents: r.stake_cents, terms: describe(mk, side, r.line), other_terms: kind === "custom" ? "the other side"
      : describe(mk, oSide, kind === "spread" ? -Number(r.line) : r.line),
    proposer: cents.proposer, accepter_side: cents.accepter, created: r.created, expires: r.expires,
    matched_at: r.matched_at || null, result: r.result || null, net_cents: r.net_cents ?? null, why: r.why || null,
    reason: r.reason || null, parent: r.parent || null, countered_by: r.countered_by || null, buttons: [] };
  if (r.state === "confirming") {
    v.new_line = r.new_line; v.new_odds = r.new_odds;
    v.new_terms = describe(mk, side, r.new_line);
    v.new_proposer = sidesCents(r.stake_cents, r.new_odds).proposer;
  }
  if (mv) {
    const s = sidesCents(r.stake_cents, mv.odds).accepter;          // what taking it now would mean
    v.moved = { line: mv.line, odds: mv.odds, terms: describe(mk, side, mv.line), risk: s.risk, win: s.win };
    try { checkRisk(r.stake_cents, mv.odds, bm?.cap_dollars); } catch { v.over = true; }
  }
  if (r.state === "open") {
    if (mine) v.buttons = ["withdraw"];
    else if ((r.receiver === null || r.receiver === m) && !declinedBy(r).includes(m)) {
      const bad = kind !== "custom" && oSide && against(m, mk, oSide);
      if (bad) v.note = "You can't take this one: it's against your own team.";
      else if (v.over) v.buttons = ["decline"];                       // D5: past the cap at the number now
      else v.buttons = kind === "custom" || mv ? ["accept", "decline"] : ["accept", "counter", "decline"];   // moved: the mock's two
    }
  } else if (r.state === "confirming") {
    if (mine) v.buttons = ["confirm", "withdraw"];
    else if (isAccepter) v.note = `Waiting for ${r.proposer} to confirm at the new number.`;
  } else if (kind === "custom" && commissioner && commissioner === m && (r.state === "matched" || r.state === "settled")) {
    v.buttons = ["mark_proposer", "mark_accepter", "mark_void"];         // the commissioner's one tap
  }
  return v;
}

// The line at the top of his GM page ("Bets · 2 waiting for you", "Bets · 1 open"), or null.
export function betsSummary(views) {
  const waiting = views.filter((v) => v.buttons.some((b) => b === "accept" || b === "confirm")).length;
  const open = views.filter((v) => OPEN_STATES.includes(v.state)).length;
  if (waiting) return `Bets · ${waiting} waiting for you`;
  if (open) return `Bets · ${open} open`;
  return "Bets";
}


// ------------------------------------------------------------------ the page (the slip and the hub's #bet= link)

// "#bet=m%3A8%3ADana%7CMarcus%3Amoneyline" -> "m:8:Dana|Marcus:moneyline"; anything else -> null (the hub's Bet links).
export function betFromHash(hash) {
  const m = /^#bet=([^&#]{1,120})$/.exec(String(hash || ""));
  if (!m) return null;
  let t;
  try { t = decodeURIComponent(m[1]); } catch { return null; }
  return /^(m:\d{1,2}:[A-Za-z0-9 _.|-]{3,70}:(moneyline|spread|total)|s:(title|playoff|cup):[A-Za-z][A-Za-z0-9 _.-]{0,31}|c)$/.test(t) ? t : null;
}

// The bet slip's view (screen B). st: {market, side, stake, to, custom, custom_odds, text, counter: row view|null}.
// -> {title, sub, sides: [{side, label, disabled}], note, cap, risk, win, to: [names], send, error, ready}.
export function slipView(bm, me, managers, st) {
  const out = { title: "New bet", sub: "", sides: [], note: "", cap: Number(bm?.cap_dollars) || null, risk: null, win: null,
    to: ["anyone", ...managers.filter((x) => x !== me)], send: "Send to the league", error: "", ready: false };
  let mo;
  try { mo = marketOf(bm, st.market); } catch (e) { out.error = e.message; return out; }
  const mk = { ...mo.market, ...(mo.kind === "custom" ? { text: st.text || "" } : {}) };
  out.name = marketName(mk);
  out.custom = mo.kind === "custom";
  if (mo.kind === "moneyline" && mo.win) out.sub = `Moneyline · ${mk.a} ${mo.win.a}%`;
  else if (mo.kind === "season") out.sub = `${mo.label} · ${mk.m} ${mo.chance}% · ends ${mo.ends}`;
  else if (mo.kind !== "custom") out.sub = `${mo.kind === "spread" ? "Spread" : "Total"} · even money`;
  if (!mo.open) { out.error = mo.why; return out; }
  if (mo.kind !== "custom") {
    for (const side of SIDES[mo.kind]) {
      const s = mo.sides[side];
      const odds = st.custom && Number.isInteger(Number(st.custom_odds)) && side === st.side ? Number(st.custom_odds) : s.odds;
      const words = describe(mk, side, s.line);
      const o = Number.isInteger(odds) ? ` ${oddsText(odds)}` : "";
      const label = mo.kind === "moneyline" ? `${side === "a" ? mk.a : mk.b}${o}`
        : mo.kind === "season" ? `${side === "yes" ? "Yes" : "No"}${o}` : words;
      out.sides.push({ side, label, disabled: against(me, mk, side), words });
    }
    if (out.sides.some((x) => x.disabled)) out.note = "You can't bet against your own team.";
  }
  if (st.counter) { out.title = `Counter ${st.counter.from}`; out.to = [st.counter.from]; out.send = `Send to ${st.counter.from} as your counter`; }
  else if (st.to && st.to !== "anyone") out.send = `Send to ${st.to}`;
  try {
    const p = checkProposal(bm, managers, me, { market: st.market, side: st.side, stake: st.stake,
      to: st.counter ? st.counter.from : st.to, custom_odds: st.custom ? st.custom_odds : null, text: st.text });
    const c = sidesCents(p.stake_cents, p.odds);
    out.risk = usd(c.proposer.risk); out.win = usd(c.proposer.win);
    out.terms = `${describe(p.market, p.side, p.line)} at ${oddsText(p.odds)}`;
    out.ready = true;
  } catch (e) { out.error = st.side || out.custom ? e.message : ""; }
  return out;
}

// One bet's card (screen C; the panel and the GM page's lists): {head, line, tiles: [[label, value, cls]], note, chip,
// buttons}. v: betView's view for this manager.
export function betCardView(v) {
  const who = v.mine ? "You" : v.from;
  const o = { head: "", line: "", tiles: [], note: v.note || "", chip: "", tone: "", buttons: [...v.buttons], reason: v.reason || "" };
  const money = `$${v.stake_cents / 100}`;
  const at = v.custom ? ` at ${oddsText(v.odds)} (custom odds)` : v.kind === "moneyline" || v.kind === "season" ? `, ${oddsText(v.odds)}` : "";
  o.line = `${who} ${v.mine ? "bet" : "bets"} ${v.terms}${at}, ${money}.`;
  if (v.state === "open" && !v.mine && v.note) {     // he can't take it (his own team): no risk, no "if you accept"
    o.head = `Bet proposed${v.to ? " to you" : ""}`;
  } else if (v.state === "open" && !v.mine) {
    o.head = v.moved ? "Line moved" : `Bet proposed${v.to ? " to you" : ""}`;
    const now = v.moved || v.accepter_side;                         // the number his Accept takes (D14)
    o.tiles = [["You'd risk", usd(now.risk), ""], ["To win", usd(now.win), "up"]];
    o.note = o.note || `You'd be taking ${v.other_terms}${v.kind === "moneyline" || v.kind === "season" ? ` at ${oddsText(-v.odds)}` : ""}.`
      + (v.to ? "" : " Open to anyone: the first to accept takes it.");
    if (v.moved) {
      o.note = `${v.kind === "total" ? "The total" : v.kind === "spread" ? "The spread" : "The odds"} moved from `
        + `${v.kind === "moneyline" || v.kind === "season" ? oddsText(v.odds) : v.terms} to `
        + `${v.kind === "moneyline" || v.kind === "season" ? oddsText(v.moved.odds) : v.moved.terms} since ${v.from} sent it. `
        + (v.over ? "One of you could lose more than the cap at that number, so it can't be taken now."
          : `If you accept, ${v.from} confirms at the new number before the bet is made.`);
      o.tone = "warn";
    }
  } else if (v.state === "open") {
    o.head = `Your bet · open to ${v.to || "anyone"}`;
    o.tiles = [["You risk", usd(v.proposer.risk), ""], ["You win", usd(v.proposer.win), "up"]];
  } else if (v.state === "confirming") {
    o.head = "Line moved";
    o.tiles = [["Now", v.new_terms + (v.kind === "moneyline" || v.kind === "season" ? ` ${oddsText(v.new_odds)}` : ""), ""],
      [v.mine ? "You'd win" : "You'd risk", usd(v.mine ? v.new_proposer.win : v.new_proposer.win), v.mine ? "up" : ""]];
    o.note = v.mine ? `${v.accepter} accepted after the line moved. Confirm at the new number and it's a bet.` : o.note;
    o.tone = "warn";
  } else if (v.state === "matched") {
    o.head = "Bet matched"; o.chip = "Matched";
    o.line = `${v.from} bets ${v.terms}${at}, ${money}; ${v.accepter} takes ${v.other_terms}.`;
  } else if (v.state === "settled") {
    o.head = "Bet settled"; o.chip = v.result === "push" ? "Push" : v.result === "void" ? "Void" : "Settled";
    o.line = `${v.from} bet ${v.terms}${at}, ${money}; ${v.accepter} took ${v.other_terms}.`;
    const net = v.net_cents || 0;
    o.note = v.result === "push" || v.result === "void" ? `${v.result === "push" ? "Push" : "Void"}: stakes back.${v.why ? ` ${v.why}` : ""}`
      : `${v.result === "proposer" ? v.from : v.accepter} won ${usd(Math.abs(net))}.${v.why ? ` ${v.why}` : ""}`;
  } else {
    o.head = { declined: "Declined", withdrawn: "Withdrawn", expired: "Expired", countered: "Countered" }[v.state] || v.state;
    o.tone = "off";
    o.note = { declined: v.mine ? `${v.to || "They"} declined it.` : "You declined it.", withdrawn: v.mine ? "You withdrew it." : `${v.from} withdrew it.`,
      expired: "Its market closed before anyone took it.", countered: v.mine ? `${v.to} sent a counter.` : "You sent a counter." }[v.state] || "";
  }
  return o;
}

// ------------------------------------------------------------------ settling (the engine's results)

const RESULTS = ["proposer", "accepter", "push", "void"];
// The proposer's net for a result (modules/bets.net_of): the check on the engine's number.
export function netOf(stakeCents, odds, result) {
  if (!RESULTS.includes(result)) throw new BetRefused("not a result");
  const s = sidesCents(stakeCents, odds);
  return result === "proposer" ? s.proposer.win : result === "accepter" ? -s.proposer.risk : 0;
}
