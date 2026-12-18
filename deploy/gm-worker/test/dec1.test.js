// DEC1 (12-18): the GM's one number format, public/numfmt.js: one decimal on every measured number, the hub's
// rounding (modules/hub_v2/text.py's num1), counts whole on a chart.
import test from "node:test";
import assert from "node:assert/strict";
import { num1, signed1, share1, pctOf, signedPctOf, tenths, isCountUnit } from "../public/numfmt.js";
import { fmt } from "../public/charts.js";
import { numText, lineText } from "../public/bets.js";

test("num1 and signed1 print as the hub's text.num1 / signed1", () => {
  assert.equal(num1(1756), "1,756.0");
  assert.equal(num1(-12.45), "\u221212.4");          // Python: f"{-12.45:.1f}" == "-12.4" (the double is below .45)
  assert.equal(num1(43.25), "43.2");                 // an exact tie goes to even, as Python's format does
  assert.equal(num1(43.75), "43.8");
  assert.equal(num1(-43.25), "\u221243.2");
  assert.equal(num1(0.25), "0.2");
  assert.equal(num1(-0.04), "0.0");
  assert.equal(num1(866.5500000001), "866.5");       // a sum's drift taken off: 866.55 prints as Python prints it
  assert.equal(signed1(51), "+51.0");
  assert.equal(signed1(-181.53), "\u2212181.5");
  assert.equal(signed1(0.04), "0.0");
  assert.equal(share1(64), "64.0%");
  assert.equal(pctOf(0.0405), "4.0%");                // as Python prints 100 * 0.0405
  assert.equal(signedPctOf(-0.004), "\u22120.4%");
  assert.equal(tenths(2.675), 27);
});

test("a chart's numbers: one decimal; a count's unit keeps whole numbers", () => {
  assert.equal(fmt(40, "pts"), "40.0 pts");
  assert.equal(fmt(19.2, "%"), "19.2%");
  assert.equal(fmt(3, "games"), "3 games");
  assert.ok(isCountUnit("games") && isCountUnit("Starts") && !isCountUnit("pts") && !isCountUnit("%"));
});

test("a line's spread and total: one decimal", () => {
  assert.equal(numText(3330), "3,330.0");
  assert.equal(lineText(-181.5), "\u2212181.5");
  assert.equal(lineText(3), "+3.0");
});
