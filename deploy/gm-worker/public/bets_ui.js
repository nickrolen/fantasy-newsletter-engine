// BT1 (claude/HANDOFF_BT1_BETS_2026-12-17.md; the mock's screens B and C): the bets on his GM page, while BETS_LIVE is on
// for him (/bet_status says). A line at the top ("Bets · 2 waiting for you") opens into the bet slip and his bets' cards.
// The slip: the market, his side (his own team's other side greyed: "You can't bet against your own team."), the stake
// (whole dollars, up to the cap), who it's offered to (anyone, or one manager), the engine's odds or "Custom odds ›",
// what he risks and what he wins, and Send. It opens from the hub's Bet links (#bet=<market>), from his GM's propose_bet
// (the "betslip" event, filled in: only his Send proposes), and from Counter. Every price is the Worker's (its snapshot
// markets): the page only shows them. Drawn with textContent only (the page's CSP). The pure parts are bets.js's.

import { slipView, betCardView, betsSummary, betFromHash, marketOf, oddsText, lineText, numText, clockText, OPEN_STATES, POLL_MS } from "./bets.js";

const LABELS = { accept: "Accept", counter: "Counter", decline: "Decline", withdraw: "Withdraw", confirm: "Confirm at the new number",
  mark_proposer: "Proposer won", mark_accepter: "Accepter won", mark_void: "Void" };
const ROUTES = { accept: "/bet_accept", decline: "/bet_decline", withdraw: "/bet_withdraw", confirm: "/bet_confirm" };
const QUICK = [10, 20, 50];

export function initBets({ $, el, api, who, signOut, location = globalThis.location, history = globalThis.history }) {
  let live = false, views = [], bm = null, hours = { open: false, why: "", until: null }, mgrs = [], comm = false;
  let slip = null, slipErr = "", cardErr = {}, timer = null, wantHash = null, busyAct = false;

  const box = () => $("bets");

  function clear() {
    clearTimeout(timer); timer = null;
    live = false; views = []; bm = null; slip = null; slipErr = ""; cardErr = {};
    draw();
  }

  async function poll(once = false) {
    if (!once) { clearTimeout(timer); timer = null; }
    const me = who();
    if (!me) return;
    let r;
    try { r = await api("/bet_status", { manager: me.manager, token: me.token }); } catch (e) {
      if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
      return;
    }
    if (who() !== me) return;
    live = r.live === true;
    views = Array.isArray(r.bets) ? r.bets.filter((v) => v && typeof v.id === "string" && typeof v.state === "string") : [];
    bm = r.markets || null;
    hours = r.hours || { open: false, why: "", until: null };
    mgrs = Array.isArray(r.managers) ? r.managers : [];
    comm = r.commissioner === true;
    if (live && wantHash) { const k = wantHash; wantHash = null; openSlip({ market: k }); return; }
    draw();
    if (!timer && views.some((v) => OPEN_STATES.includes(v.state))) timer = setTimeout(() => { timer = null; poll(); }, POLL_MS);
  }

  // The hub's Bet link (#bet=<market>): the slip opens once (after /bet_status), and the address loses the fragment.
  function takeHash() {
    const k = betFromHash(location?.hash);
    if (!k) return;
    try { history?.replaceState(null, "", `${location.pathname || ""}${location.search || ""}`); } catch { /* opened once anyway */ }
    if (live) openSlip({ market: k }); else { wantHash = k; poll(true); }
  }

  // The slip, filled in (the GM's propose_bet, a Bet link, or Counter). Nothing is sent until his tap.
  function openSlip(d, counter = null) {
    slip = { market: String(d.market || ""), side: d.side || null, stake: Number.isInteger(d.stake) ? d.stake : null,
      to: d.to || "anyone", custom: d.custom_odds !== undefined && d.custom_odds !== null, custom_odds: d.custom_odds ?? null,
      text: d.text || "", counter };
    if (slip.market === "c") slip.custom = true;
    slipErr = "";
    draw(true);
  }

  function me() { return who()?.manager || ""; }

  function draw(open = false) {
    const b = box();
    if (!b) return;
    if (!live) { b.hidden = true; b.textContent = ""; return; }
    const wasOpen = b.querySelector("details")?.open ?? false;
    b.textContent = "";
    const d = el("details", "dbox");
    d.open = open || wasOpen;
    d.append(el("summary", "dsum", betsSummary(views)));
    const list = el("div", "dlist");
    if (slip) list.append(slipEl());
    else {
      const top = el("div", "pcard bslipbar");
      top.append(el("p", "psm", hours.open ? (hours.until ? `Bets open until the first tip, ${clockText(hours.until)}.`
        : "Bets open all day: no games today.") : hours.why));
      const nb = el("button", "btn sec", "Write a custom bet");
      nb.type = "button";
      nb.disabled = !hours.open;
      nb.addEventListener("click", () => openSlip({ market: "c" }));
      const row = el("div", "pbtns");
      row.append(nb);
      top.append(row);
      list.append(top);
    }
    const order = [...views].sort((x, y) => rank(x) - rank(y));
    for (const v of order.slice(0, 20)) list.append(cardEl(v));
    d.append(list);
    b.append(d);
    b.hidden = false;
  }
  const rank = (v) => (v.buttons.some((x) => x === "accept" || x === "confirm") ? 0 : OPEN_STATES.includes(v.state) ? 1
    : v.state === "matched" ? 2 : v.state === "settled" ? 3 : 4);

  // ---------------------------------------------------------------- the slip (screen B)
  function slipEl() {
    const sv = slipView(bm, me(), mgrs, slip);
    const c = el("div", "pcard mcard bslip");
    c.append(el("p", "ph", sv.title));
    if (sv.name) c.append(el("p", "mv", sv.name));
    if (sv.sub) c.append(el("p", "pwhen", sv.sub));
    if (!hours.open) c.append(el("p", "preason", hours.why));
    if (sv.custom) {
      const lab = el("label", "", "The bet, in words");
      const ta = el("textarea", "btext");
      ta.maxLength = 200;
      ta.value = slip.text;
      ta.addEventListener("input", () => { slip.text = ta.value; refresh(c); });
      lab.append(ta);
      c.append(lab);
    } else if (sv.sides.length) {
      c.append(el("p", "blab", "Your side"));
      const seg = el("div", "bseg");
      for (const s of sv.sides) {
        const x = el("button", "", s.label);
        x.type = "button";
        x.disabled = s.disabled || !!slip.counter;
        x.setAttribute("aria-pressed", String(slip.side === s.side));
        x.addEventListener("click", () => { slip.side = s.side; draw(true); });
        seg.append(x);
      }
      c.append(seg);
      if (sv.note) c.append(el("p", "psm", sv.note));
    }
    c.append(el("p", "blab", "Stake"));
    const srow = el("div", "bstake");
    const inp = el("input", "bamt");
    inp.type = "number"; inp.inputMode = "numeric"; inp.min = "1"; inp.step = "1";
    if (sv.cap) inp.max = String(sv.cap);
    inp.value = slip.stake ? String(slip.stake) : "";
    inp.placeholder = "$";
    inp.setAttribute("aria-label", "Stake in dollars");
    inp.addEventListener("input", () => { const n = Number(inp.value); slip.stake = Number.isInteger(n) && n > 0 ? n : null; refresh(c); });
    srow.append(inp);
    for (const q of QUICK.filter((x) => !sv.cap || x <= sv.cap)) {
      const x = el("button", "", `$${q}`);
      x.type = "button";
      x.setAttribute("aria-pressed", String(slip.stake === q));
      x.addEventListener("click", () => { slip.stake = q; draw(true); });
      srow.append(x);
    }
    c.append(srow);
    if (sv.cap) c.append(el("p", "psm", `Neither of you can lose more than $${sv.cap}.`));
    const tiles = el("div", "btiles");
    tiles.append(tile("You risk", sv.risk || "—"), tile("You win", sv.win || "—", "bup"));
    c.append(tiles);
    if (!slip.counter) {
      c.append(el("p", "blab", "Offer it to"));
      const seg = el("div", "bseg");
      for (const t of sv.to) {
        const x = el("button", "", t === "anyone" ? "Anyone" : t);
        x.type = "button";
        x.setAttribute("aria-pressed", String((slip.to || "anyone") === t));
        x.addEventListener("click", () => { slip.to = t; draw(true); });
        seg.append(x);
      }
      c.append(seg);
    }
    const orow = el("div", "bodds");
    if (slip.custom) {
      const lab = el("label", "", sv.custom ? "Odds for your side (both agree)" : "Custom odds for your side (both agree)");
      const oi = el("input", "bamt");
      oi.type = "number"; oi.inputMode = "numeric"; oi.step = "5";
      oi.value = slip.custom_odds === null || slip.custom_odds === undefined ? "" : String(slip.custom_odds);
      oi.placeholder = "+100";
      oi.addEventListener("input", () => { const n = Number(oi.value); slip.custom_odds = Number.isInteger(n) ? n : null; refresh(c); });
      lab.append(oi);
      orow.append(lab);
      if (!sv.custom) {
        const back = el("button", "link", "The engine's odds");
        back.type = "button";
        back.addEventListener("click", () => { slip.custom = false; slip.custom_odds = null; draw(true); });
        orow.append(back);
      }
    } else {
      orow.append(el("span", "psm", "Odds: the engine's line"));
      const co = el("button", "link", "Custom odds ›");
      co.type = "button";
      co.addEventListener("click", () => { slip.custom = true; draw(true); });
      orow.append(co);
    }
    c.append(orow);
    const row = el("div", "pbtns");
    const cancel = el("button", "btn sec", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", () => { slip = null; slipErr = ""; draw(true); });
    const send = el("button", "btn bsend", sv.send);
    send.type = "button";
    send.disabled = !sv.ready || !hours.open || busyAct;
    send.addEventListener("click", () => sendSlip());
    row.append(cancel, send);
    c.append(row);
    c.append(el("p", "psm", "Record only. Settled with the season's money in April."));
    const e = el("p", "perr berr", slipErr || (slip.side || sv.custom ? sv.error : ""));
    c.append(e);
    return c;
  }
  function tile(label, value, cls = "") {
    const t = el("div", "btile");
    t.append(el("span", "blab", label), el("b", cls, value));
    return t;
  }
  // a keystroke: only the money and the Send button change (the input keeps its focus)
  function refresh(c) {
    const sv = slipView(bm, me(), mgrs, slip);
    const bs = c.querySelectorAll(".btile b");
    if (bs[0]) bs[0].textContent = sv.risk || "—";
    if (bs[1]) bs[1].textContent = sv.win || "—";
    const s = c.querySelector(".bsend");
    if (s) s.disabled = !sv.ready || !hours.open || busyAct;
    const e = c.querySelector(".berr");
    if (e) e.textContent = slipErr || (slip.side || sv.custom ? sv.error : "");
  }

  // D14: the engine's number this slip shows for his side: the Worker sends nothing at another one. Custom odds are his.
  function shown() {
    if (slip.custom || !slip.side) return undefined;
    try {
      const s = marketOf(bm, slip.market).sides[slip.side];
      return s && Number.isInteger(s.odds) ? { odds: s.odds, line: s.line ?? null } : undefined;
    } catch { return undefined; }
  }

  async function sendSlip() {
    const w = who();
    if (!w || !slip || busyAct) return;
    busyAct = true;
    const saw = shown();
    const body = slip.counter
      ? { manager: w.manager, token: w.token, bet: slip.counter.id, stake: slip.stake, custom_odds: slip.custom ? slip.custom_odds : undefined, saw }
      : { manager: w.manager, token: w.token, market: slip.market, side: slip.side, stake: slip.stake,
        to: slip.to === "anyone" ? null : slip.to, custom_odds: slip.custom ? slip.custom_odds : undefined,
        text: slip.market === "c" ? slip.text : undefined, saw };
    try {
      await api(slip.counter ? "/bet_counter" : "/bet_propose", body);
      slip = null; slipErr = "";
      busyAct = false;
      await poll(true);
      draw(true);
    } catch (e) {
      busyAct = false;
      if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
      slipErr = e.message;
      if (e.status === 409) await poll(true);               // the line moved: the slip shows the new number
      draw(true);
    }
  }

  // ---------------------------------------------------------------- a bet's card (screen C)
  function cardEl(v) {
    const cv = betCardView(v);
    const c = el("div", `pcard mcard bcard${cv.tone === "warn" ? " bwarn" : cv.tone === "off" ? " moff" : ""}`);
    const h = el("p", "ph", cv.head);
    if (cv.chip) h.append(el("span", "bchip", cv.chip));
    c.append(h, el("p", "mv", cv.line));
    if (cv.tiles.length) {
      const t = el("div", "btiles");
      for (const [l, val, cls] of cv.tiles) t.append(tile(l, val, cls ? `b${cls}` : ""));
      c.append(t);
    }
    if (cv.note) c.append(el("p", "psm", cv.note));
    if (cv.reason) c.append(el("p", "preason", cv.reason));
    if (cv.buttons.length) {
      const row = el("div", "pbtns");
      for (const k of cv.buttons) {
        const label = k === "accept" && v.moved ? `Accept at ${v.kind === "moneyline" || v.kind === "season" ? oddsText(v.moved.odds)
          : v.kind === "spread" ? lineText(v.moved.line) : numText(v.moved.line)}` : LABELS[k];
        const x = el("button", k === "accept" || k === "confirm" ? "btn" : "btn sec", label);
        x.type = "button";
        x.disabled = (!hours.open && (k === "accept" || k === "confirm" || k === "counter")) || busyAct;
        x.addEventListener("click", () => act(k, v));
        row.append(x);
      }
      c.append(row);
    }
    if (cardErr[v.id]) c.append(el("p", "perr", cardErr[v.id]));
    return c;
  }

  async function act(k, v) {
    const w = who();
    if (!w || busyAct) return;
    if (k === "counter") { openSlip({ market: v.mkey, side: v.other, stake: v.stake_cents / 100, to: v.from }, v); return; }
    busyAct = true;
    cardErr = {};
    try {
      if (k.startsWith("mark_")) await api("/bet_mark", { manager: w.manager, token: w.token, bet: v.id, result: k.slice(5) });
      else {                                                // D14: he takes the number this card shows, no other
        const n = v.moved || v;
        await api(ROUTES[k], { manager: w.manager, token: w.token, bet: v.id,
          ...(k === "accept" ? { saw: { odds: n.odds, line: n.line ?? null } } : {}) });
      }
    } catch (e) {
      if (e.status === 401) { busyAct = false; return signOut("Your passphrase changed. Sign in again."); }
      cardErr[v.id] = e.message;
    }
    busyAct = false;
    await poll(true);
    draw(true);
  }

  return { poll, openSlip, takeHash, clear, state: () => ({ live, views, slip, hours }) };
}
