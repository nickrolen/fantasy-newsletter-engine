// GP1 (claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md; design s.8 phase b): the GM prices moves.
// The pure parts the Worker's pricing routes share (src/index.js holds the routes):
//
//   normMoves(managers, m, text)   the moves in gm_price's grammar shape, his name first ("Nick: +A -B");
//                                  refused (MovesRefused) when the text names another manager, or isn't
//                                  the grammar's shape. The engine's full check runs in the job.
//   whenLabel(snap, moves)         "Mon 12-14 window · week 8 add" / "Chat claim · joins Mon 12-14 · week 7 add"
//                                  (LC1: "claim week 9" -> "Chat claim · joins Mon 12-21 · week 8 add")
//   dispatchRequest(env, id)       the GitHub workflow_dispatch call: ONLY the job id as input
//   readMessage(job, result)       the automatic turn that asks the GM for its read of a result
//   PROPOSE_DEF                    the propose_price tool (constant text: the tools are in the cached prefix)
//
// The flow: the GM calls propose_price -> the page draws a confirm card -> his tap POSTs /price -> the
// Worker stores a job (D1 price_jobs) and dispatches ask.yml with the job id -> the runner GETs
// /price_job/<id> (upload token), prices it (scripts/ask.py gm-price), POSTs /price_result -> the page
// (polling /price_status) draws the result card and asks the GM for its read (/chat price_read, not
// counted against the day's messages), stores both encrypted, and acks (/price_ack): the plain text goes.

export const PROPOSE = "propose_price";
export const JOB_ID_RE = /^[A-Za-z0-9_-]{22}$/;      // 16 random bytes, base64url (the chats' id rule)
export const MOVES_CHARS = 400;
export const WHY_CHARS = 400;
export const PRICE_TIMEOUT_S = 300;                  // no result 5 minutes after the tap: failed, refunded
// G2: a trade is two season passes (~1.5 min of engine time at 20,000 sims, ~2.5 min tap to card measured
// 12-08), so its job gets 7 minutes before it is failed and given back.
export const TRADE_TIMEOUT_S = 420;
export const RESULT_TTL_S = 86400;                   // an undelivered result's plain text: 24 hours at most

export class MovesRefused extends Error {}

const HEAD_RE = /^\s*([A-Za-z][A-Za-z .'-]*?)\s*:\s*([\s\S]*)$/;     // gm_price.HEAD_RE
const BODY_RE = /^[\p{L}\p{M}0-9 .,'’+\-;]+$/u;

// The moves as the job will price them: "<his name>: <steps>". The manager is the session's, never the
// model's: a text with another manager's prefix (at the start or on any step) is refused; a text with no
// prefix gets his. Only the grammar's shape is checked here (the engine's checks run in the job).
export function normMoves(managers, m, text) {
  if (typeof text !== "string") throw new MovesRefused("no moves given");
  let t = text.replace(/^\s*price\s*:/i, "").trim();
  if (!t) throw new MovesRefused("no moves given");
  if (t.length > MOVES_CHARS) throw new MovesRefused(`moves are limited to ${MOVES_CHARS} characters`);
  if (/[\u0000-\u001f\u007f]/.test(t)) throw new MovesRefused("one request, on one line");
  const isMgr = (s) => managers.find((x) => x.toLowerCase() === String(s).trim().toLowerCase()) || null;
  const h = t.match(HEAD_RE);
  if (h && isMgr(h[1])) {
    if (isMgr(h[1]) !== m) throw new MovesRefused(`only ${m}'s own moves can be priced here`);
    t = h[2].trim();
  } else if (h) {
    throw new MovesRefused(`start with his name and a colon ("${m}: +<add> -<drop>")`);
  }
  for (const seg of t.split(";")) {
    const s = seg.trim();
    if (!s) throw new MovesRefused("an empty step between semicolons");
    const hh = s.match(HEAD_RE);
    if (hh && isMgr(hh[1])) throw new MovesRefused(`only ${m}'s own moves can be priced here`);
  }
  if (!BODY_RE.test(t)) throw new MovesRefused("that isn't the price grammar (+add -drop, IL+, to IL, claim, hold, weeks)");
  if (!/\+|^\s*hold\b|;\s*hold\b|\bIL-\s*\S/i.test(t)) throw new MovesRefused("every pricing adds a player or holds one (a trade is priced with propose_trade)");
  return `${m}: ${t.replace(/\s+/g, " ")}`;
}

// ---------------------------------------------------------------- G2: trades
// claude/HANDOFF_G2_TRADE_PRICING_2026-12-08.md. The GM proposes a trade (propose_trade): the same confirm
// card, /price with kind "trade", the same counter, give-back and dispatch (the job id only); the engine
// (modules/gm_trade.py) checks every rule and prices both teams. Here, the SHAPE only:
//   normTrade(managers, m, text)   "<A> trade <B>: gives ...; gets ...[; <X> drops ...][; <X> adds ...]" with HIS name on one
//                                  side (either: the engine prices it from his side); one line; the grammar's
//                                  characters. Refused with TradeShapeRefused.
//   isTrade(text)                  a trade's head (the job's kind, from its text)
//   timeoutFor(text)               TRADE_TIMEOUT_S for a trade, else PRICE_TIMEOUT_S
export const PROPOSE_TRADE = "propose_trade";
export class TradeShapeRefused extends Error {}
const TRADE_HEAD_RE = /^\s*([A-Za-z][A-Za-z .'-]*?)\s+trades?\s+([A-Za-z][A-Za-z .'-]*?)\s*:\s*([\s\S]*)$/i;
const TRADE_BODY_RE = /^[\p{L}\p{M}0-9 .,'’+\-;()]+$/u;

export function isTrade(text) { return TRADE_HEAD_RE.test(String(text || "")); }
export function timeoutFor(text) { return isTrade(text) ? TRADE_TIMEOUT_S : PRICE_TIMEOUT_S; }

export function normTrade(managers, m, text) {
  if (typeof text !== "string") throw new TradeShapeRefused("no trade given");
  const t = text.replace(/^\s*price\s*:/i, "").trim();
  if (!t) throw new TradeShapeRefused("no trade given");
  if (t.length > MOVES_CHARS) throw new TradeShapeRefused(`a trade is limited to ${MOVES_CHARS} characters`);
  if (/[\u0000-\u001f\u007f]/.test(t)) throw new TradeShapeRefused("one trade, on one line");
  const h = t.match(TRADE_HEAD_RE);
  if (!h) throw new TradeShapeRefused(`start with the two managers ("${m} trade <Manager>: gives ...; gets ...")`);
  const isMgr = (s) => managers.find((x) => x.toLowerCase() === String(s).trim().toLowerCase()) || null;
  const a = isMgr(h[1]), b = isMgr(h[2]);
  if (!a || !b) throw new TradeShapeRefused(`name two of the league's managers (${managers.join(", ")})`);
  if (a === b) throw new TradeShapeRefused("a trade needs two different managers");
  if (a !== m && b !== m) throw new TradeShapeRefused(`only trades involving ${m}'s own team can be priced here`);
  const body = h[3].trim();
  if (!TRADE_BODY_RE.test(body)) throw new TradeShapeRefused("that isn't the trade grammar (gives ...; gets ...; <Manager> drops ...; <Manager> adds ...)");
  if (!/(^|;)\s*gives\s+\S/i.test(body) || !/(^|;)\s*gets\s+\S/i.test(body)) {
    throw new TradeShapeRefused("name both sides: gives ...; gets ...");
  }
  return `${a} trade ${b}: ${body.replace(/\s+/g, " ").replace(/\s*;\s*/g, "; ")}`;
}

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
function md(iso) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(iso || ""));
  if (!m) return "";
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return `${DOW[d.getUTCDay()]} ${m[2]}-${m[3]}`;
}

// When the moves would happen, from the snapshot's league.move (the engine's horizon) and league.weeks.
// A claim (or any move once the window has closed) joins the next week's Monday and uses this week's add.
// LC1: "claim week N" joins week N's Monday and uses a week N-1 add (gm_price: one claim week a request).
export const CLAIM_WEEK_RE = /\bclaim\s+(?:week|wk)\s*(\d{1,2})\b/i;
export function whenLabel(snap, moves) {
  const mv = snap?.league?.move;
  if (!mv || !Number.isInteger(mv.budget_week)) return "";
  const later = CLAIM_WEEK_RE.exec(String(moves || ""));
  if (later) {
    const n = Number(later[1]);
    const day = snap?.league?.weeks?.[String(n)]?.[0];
    return `Chat claim · joins ${day ? md(day) : `week ${n}`} · week ${n - 1} add`;
  }
  const bw = mv.budget_week;
  if (/\bIL-/i.test(String(moves || "")) && !String(moves).includes("+")) {      // GM6: an activation with a drop: no add
    const d = md(mv.effective);
    return d ? `${d} window` : "The next window";
  }
  const claim = mv.kind === "chat" || /\bclaim\b/i.test(String(moves || ""));
  if (claim) {
    const joins = mv.kind === "chat" ? md(mv.effective) : md(snap?.league?.weeks?.[String(bw + 1)]?.[0]);
    return `Chat claim${joins ? ` · joins ${joins}` : ""} · week ${bw} add`;
  }
  const win = md(mv.effective);
  return `${win ? `${win} window` : "This week's window"} · week ${bw} add`;
}

// GitHub's workflow_dispatch: the job id is the only input (the runner fetches the moves by it).
export function dispatchRequest(env, id) {
  const repo = env.GITHUB_REPO || "nickrolen/newsletter-state";
  const wf = env.GITHUB_WORKFLOW || "ask.yml";
  return {
    url: `https://api.github.com/repos/${repo}/actions/workflows/${wf}/dispatches`,
    init: {
      method: "POST",
      headers: { Authorization: `Bearer ${env.GITHUB_DISPATCH_TOKEN}`, Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "gm-chat-worker", "Content-Type": "application/json" },
      body: JSON.stringify({ ref: env.GITHUB_REF || "main", inputs: { job: id } }),
    },
  };
}

// GitHub says it's rate-limited (or the secondary limit): refund and say "busy".
export function rateLimited(r) {
  if (!r) return false;
  if (r.status === 429) return true;
  return r.status === 403 && (r.headers.get("x-ratelimit-remaining") === "0" || r.headers.get("retry-after") !== null);
}

// The automatic turn that asks for the GM's read (POST /chat with price_read; not counted against the
// day's messages). The result is the engine's; the instructions are ours.
export function readMessage(moves, res) {
  const head = "(Automatic message from the chat page, not typed by him: the pricing he asked for came back. "
    + "The text below is the engine's.)";
  if (isTrade(moves) && res?.verdict === "answered") {                 // G2
    return `${head}\nTrade: ${moves}\nPriced${res.run ? ` on ${res.run}` : ""}.\n\n${String(res.summary || "").slice(0, 12000)}\n\n`
      + "He can see the result card above. Give your read in 2-4 short sentences: what the trade does for each team "
      + "from the Monday it takes effect (title odds, expected money, the next three weeks and each team's games grid), "
      + "whether each change clears "
      + "the noise, and, for any pick, where it's likely to land and what that slot has brought back. The card marks "
      + "a change within the noise (\"~\", and the footer's \"Within the noise\") and only then: a change it doesn't "
      + "mark cleared the noise, on either side. Name any drop or add the engine chose (the card's lines), and an "
      + "open spot that waits. The picks are "
      + "never in the odds or the money: don't add them in or put a number on them. Use only these numbers and the "
      + "snapshot's; don't repeat the whole card.";
  }
  if (res?.verdict === "answered") {
    return `${head}\nRequest: ${moves}\nPriced${res.run ? ` on ${res.run}` : ""}.\n\n${String(res.summary || "").slice(0, 12000)}\n\n`
      + "He can see the result card above, with his games grid. Give your read in 2-4 short sentences: what it does "
      + "week by week, "
      + "whether it clears the noise, the title odds, and anything to watch (another team wanting the player, "
      + "the dropped player's keep chance). Use only these numbers and the snapshot's; don't repeat the whole card.";
  }
  return `${head}\nRequest: ${moves}\nThe engine refused to price it:\n\n${String(res?.summary || "").slice(0, 4000)}\n\n`
    + "Explain in a sentence or two what that means for him and what could be priced instead. "
    + "Don't propose another pricing unless he asks for one.";
}

export const PROPOSE_DEF = {
  name: PROPOSE,
  description: "Offer to have the engine price his moves (the same pricing Advice uses, on the last run's data). "
    + "It draws a confirm card on his screen; HIS tap on Price it starts it (about a minute; it uses 1 of his "
    + "daily pricings), and the numbers land in this chat later. Use it only when the answer needs an engine "
    + "number the snapshot doesn't have. Not for a trade (that's propose_trade). At most one an answer.",
  input_schema: { type: "object", properties: {
    moves: { type: "string", description: "His moves in the price grammar, his name first: \"Nick: +Jalen Okoro -Marcus Vance\". "
      + "Steps separated by \"; \" and priced in order; \"claim\" at a step's end for a chat claim; \"claim week N\" "
      + "at a step's end for a chat claim joining week N's Monday, posted during week N-1 (uses a week N-1 add): N is "
      + "league.move.weeks[0] + 1 or + 2, one claim week a request, after the moves he can make now; \"+X IL+Y\" "
      + "(Y into an open IL slot); \"+X -Y IL+Z\"; \"+X to IL\" (an injured free agent straight into an open IL slot); "
      + "\"hold X\" first (keep a returner in IL at this window); \"hold X week N\" first with a claim joining week N "
      + "(keep a returner still out that Monday in IL at that later window, the claim priced on that); "
      + "\"IL-X -Y\" on its own (bring X back from IL and drop Y there, against the drop the plan would make); "
      + "\"; without entry N\" at the end when it replaces his ledger entry N, a plan that no longer holds; "
      + "\"; weeks 8-10\" ONLY when he names the weeks he wants reported: leave it out otherwise (the engine reports "
      + "the next 3 weeks, Advice's grid, by default; never copy league.move.weeks into it)." },
    why: { type: "string", description: "One sentence: why it needs pricing (for the record)." } },
  required: ["moves", "why"] },
};

export const PROPOSE_TRADE_DEF = {
  name: PROPOSE_TRADE,
  description: "Offer to have the engine price a trade involving his team, for BOTH teams: title odds, expected money "
    + "(both pots), win % and both teams' games grids for the three weeks from the Monday it takes effect, each traded "
    + "player's keep chance, and "
    + "each traded pick's draft-slot odds with what that slot has brought back. It draws a confirm card on his screen; "
    + "HIS tap on Price it starts it (a few minutes; it uses 1 of his daily pricings), and the numbers land in this chat "
    + "later. Use it only when the answer needs a trade's numbers. At most one proposal an answer.",
  input_schema: { type: "object", properties: {
    trade: { type: "string", description: "The trade, his side first: \"Nick trade Benton: gives Pascal Siakam, 2027 1st; "
      + "gets 2027 1st (Benton)\". Players by full name, comma-separated; a pick as \"<draft year> <round>\" with its "
      + "original owner in brackets when it isn't the giving side's own (\"2027 2nd (Hayden)\"). The pick rules hold: "
      + "picks only for picks, the same number each way within each draft, no keeper-round picks. Leave out drops and adds: the engine "
      + "chooses a team's forced drop and fills an open spot the trade leaves (its Balanced value, with the trade "
      + "applied). Name one only when he asks for that one: \"; Benton drops <player>\", \"; Nick adds <player>\"." },
    why: { type: "string", description: "One sentence: why it needs pricing (for the record)." } },
  required: ["trade", "why"] },
};
