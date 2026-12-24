// The 12-24 small round: the change beside two printed numbers is their difference; a card says which pricing it was.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resultCard, tradeResultCard, nthText } from "../public/pricing.js";

test("a win chance's change is the difference of the two printed numbers", () => {
  // 53.54 -> 61.26 prints 53.5% -> 61.3%; the engine's own change, 7.72, would print +7.7%
  const w = { week: 10, opponent: "Dana", wp_before: 0.5354, wp_after: 0.6126, dwp: 0.0772 };
  const row = resultCard({ result: { total: { weeks: [w] } } }, "Marcus: +A -B").rows[0];
  assert.deepEqual(row, ["Week 10 win chance vs Dana", "53.5% → 61.3%", "+7.8%", "up"]);
  // two numbers that print the same moved by nothing, whatever their fourth digit says
  const same = resultCard({ result: { total: { weeks: [{ ...w, wp_after: 0.5351, dwp: -0.0003 }] } } }, "Marcus: +A -B").rows[0];
  assert.deepEqual(same.slice(1), ["53.5% → 53.5%", "0.0%", ""]);
});

test("a trade card names which of the day's pricings it was, and the day; an older card says nothing", () => {
  const card = (nth) => tradeResultCard({ result: { card: {} } }, "Marcus trade Dana: gives A; gets B", "p", "j", null, nth);
  assert.equal(nthText(card({ n: 3, day: "2026-12-24" }), 3), "Pricing 3 of 3 on Thu 12-24");
  assert.equal(nthText(card(null), 3), "");
  assert.equal(nthText(card({ n: 0, day: "2026-12-24" }), 3), "");
  assert.doesNotMatch(readFileSync(new URL("../public/app.js", import.meta.url), "utf8"), /`1 of \$\{capOf\(pricing\.cap\)\} today`/);
});

test("a number on the trade card never breaks after its minus sign", () => {
  assert.match(readFileSync(new URL("../public/app.css", import.meta.url), "utf8"), /\.ttab td\.n span:not\(\.tsub\)\{white-space:nowrap\}/);
});
