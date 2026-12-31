// GG1 (claude/HANDOFF_GG1_GAMES_GRID_DO_NOTHING_2026-12-30.md): the GM's move and trade cards show doing nothing, then
// only this move, and, when a player comes back from IL, a choice of who goes. Nick 12-30: "there should also be an
// option to just leave the guy in IL and do nothing. And honestly I think that should be the default setting." The
// strings are the engine's; the page puts them in place and computes nothing. Made-up league (Marcus, Tyler, Dana,
// Jordan): test/gg1_cards.json is the engine's own output on tests/test_gg1_do_nothing.py's league.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { gridOf, gridEl, gridText, stateOf, MAX_STATES } from "../public/grid.js";
import { resultCard, tradeResultCard, fitGrids, GRID_CHARS } from "../public/pricing.js";
import { makeDocument } from "./fake_dom.js";

const CARDS = JSON.parse(readFileSync(new URL("./gg1_cards.json", import.meta.url), "utf8"));
const OLD = JSON.parse(readFileSync(new URL("./gd1_cards.json", import.meta.url), "utf8"));
const PROMPT = readFileSync(new URL("../src/prompt.js", import.meta.url), "utf8");
const CSS = readFileSync(new URL("../public/app.css", import.meta.url), "utf8");
const move = () => resultCard(CARDS.move, "Marcus: +Nurk Addams -Spare", "p1", "j1");
const V = CARDS.move.result.grid.view;
const start = (t) => Number(/^\d+/.exec(t)[0]);

// The engine's own week p of its view (the default's, or a redrawn one), to compare with what the page puts together.
const engineWeek = (v, i, p) => {
  if (p < v.weeks.length) return v.weeks[p];
  const m = v.more[p - v.weeks.length];
  return { ...v.weeks[i], ...m, cells: v.weeks[i].cells.map((c, j) => m.cells[j] || c) };
};

test("the card's weeks are doing nothing, then only this move: the rows, the grid and the win line agree", () => {
  const c = move();
  const only = CARDS.move.result.only.weeks;
  c.grid.weeks.forEach((w, i) => {
    const row = c.rows.find((r) => r[0].startsWith(`Week ${only[i].week} win chance`));
    assert.equal(w.win, `Win ${row[1]}`);                    // one number, printed twice
    const starts = c.rows.find((r) => r[0] === `Week ${only[i].week} starts`);
    assert.equal(starts[2], w.change.replace("+0", "0"));
    assert.match(w.total, /^\d+ starts$/);
  });
  assert.match(c.note, /^Title odds assume your injured players come back and are activated\.$/);
  // the realistic plan's weeks stay in the result (the title odds beside them are its), and are not what the rows show
  assert.notDeepEqual(CARDS.move.result.total.weeks, only);
  assert.match(gridText(c.grid), /Wk 1 .*starts .*, Win /);
});

test("a choice puts the engine's own strings in place, every pairing of two returning players", () => {
  const c = move();
  assert.equal(V.states.length, MAX_STATES);
  V.states.forEach((s, k) => {
    const st = stateOf(c.grid, k);
    s.w.forEach((p, i) => {
      const w = engineWeek(V, i, p);
      for (const f of ["total", "change", "win", "who"]) assert.equal(st.weeks[i][f], w[f]);
      w.cells.forEach((x, j) => { for (const f of ["n", "em", "aria"]) assert.equal(st.weeks[i].cells[j][f], x[f]); });
    });
    assert.deepEqual(st.cards.map((x) => [x.title, x.choices.map((h) => [h.t, h.to, h.on])]),
      s.cards.map((x) => [x.title, x.choices.map((h) => [h.t, h.to, h.on])]));
    // the week rows for that choice are the engine's too
    const rows = c.rows.map((r, i) => (c.alts[k][i] ? [r[0], ...c.alts[k][i]] : r));
    st.weeks.forEach((w, i) => {
      const n = CARDS.move.result.only.weeks[i].week;
      assert.equal(`Win ${rows.find((r) => r[0].startsWith(`Week ${n} win chance`))[1]}`, w.win);
      assert.equal(rows.find((r) => r[0] === `Week ${n} starts`)[2], w.change.replace("+0", "0"));
    });
  });
});

test("the page: a card per returning player, full lines, the default first; a tap redraws and tells the card", () => {
  globalThis.document = makeDocument();
  const c = move(), told = [];
  const box = gridEl(c.grid, "Your games grid", (k) => told.push(k));
  let cards = box.querySelectorAll("div.gd-card");
  assert.equal(cards.length, 2);
  assert.match(cards[0].querySelector("p.gd-ct").textContent, /can come off IL Mon /);
  let bs = cards[0].querySelectorAll("button.gd-ch");
  assert.equal(bs[0].querySelector("b").textContent, "Leave him in IL");
  assert.equal(bs[0].querySelector("em").textContent, "Default");
  assert.equal(bs[0].getAttribute("aria-pressed"), "true");
  assert.match(bs[1].textContent, /^Activate him, cut .*The engine\u2019s pick$/);
  assert.match(cards[0].textContent, /You can make no other moves until he is activated\./);
  assert.equal(box.querySelectorAll("div.gd-w2").length, 3);
  const third = () => box.querySelectorAll("div.gd-w2")[2].textContent, before = third();
  const first = () => box.querySelectorAll("div.gd-w2")[0].textContent, wk1 = first();
  bs[1].click();
  assert.equal(told.length, 1);
  assert.notEqual(third(), before);
  assert.equal(first(), wk1);                                // only that week and later
  cards = box.querySelectorAll("div.gd-card");
  bs = cards[0].querySelectorAll("button.gd-ch");
  assert.equal(bs[1].getAttribute("aria-pressed"), "true");
  assert.equal(box.querySelectorAll("button.gd-c").length, 21);
  const day = box.querySelectorAll("button.gd-c").find((x) => x.querySelector("b").textContent.trim());
  day.click();
  assert.equal(box.querySelector("div.gd-dd").hidden, false);
  bs[0].click();                                             // back to the default
  assert.equal(third(), before);
  assert.equal(box.querySelector("div.gd-dd").hidden, true);
});

test("a healthy player who has to come off: no 'leave him', and why", () => {
  const c = resultCard(CARDS.healthy, "Marcus: +Nurk Addams -Mid Hart");
  const card = stateOf(c.grid, 0).cards[0];
  assert.match(card.title, /has to come off IL Mon /);
  assert.match(card.why, /healthy player in IL blocks every other move/);
  assert.ok(card.choices.every((h) => !/^Leave/.test(h.t)));
  assert.match(card.choices[0].s, /^Default \u00b7 the engine/);
});

test("the trade card: both teams' grids with their own choices, the engine's foot lines", () => {
  const c = tradeResultCard(CARDS.trade, "Marcus trade Tyler: gives Mid Hart; gets Tyler 0", "p2", "j2");
  const [a, b] = c.trade.grids;
  assert.deepEqual([a.m, b.m], ["Marcus", "Tyler"]);
  assert.ok(a.grid.alt && !b.grid.alt);
  for (const w of a.grid.weeks) assert.match(w.win, /^Win [\d.]+% \u2192 [\d.]+%$/);
  // the week they meet: the two chances add to 100 (as printed, to a tenth)
  const [x, y] = [a, b].map((g) => g.grid.weeks[0].win.match(/[\d.]+/g).map(Number));
  for (const i of [0, 1]) assert.ok(Math.abs(x[i] + y[i] - 100) < 0.11);
});

test("the card fits the chat's stored-card room: the other choices' day details go first, the choices stay", () => {
  const c = move();
  assert.ok(JSON.stringify(c).length < 60000, String(JSON.stringify(c).length));
  const big = JSON.parse(JSON.stringify(V));
  for (const w of [...big.weeks, ...big.more]) for (const x of Object.values(w.cells)) {
    x.dd = { head: "x".repeat(70), lines: [["Play", "9", `${x.iso} ${"y".repeat(300)}`]] };
  }
  const g = fitGrids([{ grid: gridOf(big) }])[0].grid;
  assert.ok(JSON.stringify(g).length <= GRID_CHARS + 2000);
  assert.equal(g.alt.states.length, V.states.length);
  assert.equal(stateOf(g, 1).cards.length, 2);
});

test("a result from before GG1 draws as before; a broken choice list leaves the default alone", () => {
  const c = resultCard(OLD.move, "Marcus: +Arjay Barrow -Fran Wagoner IL+Jay Jonsen");
  assert.equal(c.alts, undefined);
  assert.equal(c.note, undefined);
  assert.equal(c.grid.alt, undefined);
  assert.equal(c.grid.weeks[0].win, undefined);
  const bad = JSON.parse(JSON.stringify(V));
  bad.states[1].w = [0, 1, 999];
  const g = gridOf(bad);
  assert.equal(g.alt, undefined);
  assert.deepEqual(stateOf(g, 0).cards, []);
  globalThis.document = makeDocument();
  assert.equal(gridEl(g).querySelectorAll("button.gd-ch").length, 0);
});

test("the GM is told what the weeks compare, and what the title odds assume", () => {
  assert.match(PROMPT, /his roster if he makes no moves, then only this move/);
  assert.match(PROMPT, /title odds beside them assume his injured players come back and are activated/);
  assert.match(PROMPT, /win_change is what the ranking uses/);
  assert.match(CSS, /button\.gd-ch\{[^}]*width:100%;min-height:44px/);
});
