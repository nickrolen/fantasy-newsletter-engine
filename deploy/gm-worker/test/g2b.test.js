// G2b (claude/HANDOFF_G2B_TRADE_DROP_AND_FILL_2026-12-09.md): the engine picks a trade's forced drop and the
// short side's fill. The GM no longer asks for either (the prompt, the tool's description); the noise wording
// (an unmarked change cleared the noise, on both sides); the grammar's new "; <Manager> adds <player>" clause
// passes the Worker's shape check and shows on the confirm card; the result card keeps every move line the
// engine writes (drops, adds, "≈" runner-ups, an open spot that waits). Made-up league (Marcus, Tyler, Dana, Jordan).
import { test } from "node:test";
import assert from "node:assert/strict";

import { GENERAL } from "../src/prompt.js";
import { normTrade, readMessage, PROPOSE_TRADE_DEF, TradeShapeRefused } from "../src/pricing.js";
import { tradeSides, tradeResultCard } from "../public/pricing.js";

const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];
const TRADE = "Marcus trade Dana: gives Cole Vance, Ike Brandt; gets Max Pell";

test("the GM no longer asks for a drop or an add: the engine chooses them, and the card names them", () => {
  assert.ok(!/ask him which/.test(GENERAL), "the old 'ask him which' line is gone");
  assert.match(GENERAL, /a team over its 15 active spots gets the drop that costs it least on its own Balanced value with the trade applied/);
  assert.match(GENERAL, /an open spot the trade leaves gets that team's best free agent on its Balanced value/);
  assert.match(GENERAL, /with none left the spot waits for the next window/);
  assert.match(GENERAL, /Never ask him for a drop or an add, and never pick one yourself/);
  assert.match(GENERAL, /"; Benton drops X", "; Nick adds Y"/);
  const d = PROPOSE_TRADE_DEF.input_schema.properties.trade.description;
  assert.match(d, /Leave out drops and adds: the engine chooses a team's forced drop and fills an open spot/);
  assert.ok(!/names its drop/.test(JSON.stringify(PROPOSE_TRADE_DEF)));
});

test("the noise wording: the card marks a change only when it is within the noise (pinned)", () => {
  assert.match(GENERAL, /The card marks a change "~" \(and names its row under "Within the noise"\) only when it is within the noise, so every change it leaves unmarked cleared the noise, on both sides/);
  assert.match(GENERAL, /never say the card doesn't tell whether a change clears the noise/);
  const r = readMessage(TRADE, { verdict: "answered", summary: "Trade priced, from Mon 12-14: ...", run: "12-09 12:01 AM" });
  assert.match(r, /The card marks a change within the noise .* and only then: a change it doesn't mark cleared the noise, on either side/);
  assert.match(r, /Name any drop or add the engine chose/);
});

test("the adds clause passes the shape check and shows on the confirm card", () => {
  const t = `${TRADE}; Marcus adds Rory Hale`;
  assert.equal(normTrade(MGRS, "Marcus", t), t);
  assert.equal(normTrade(MGRS, "Marcus", `${TRADE};Marcus adds Rory Hale ; Dana drops Ned Ober`),
    `${TRADE}; Marcus adds Rory Hale; Dana drops Ned Ober`);
  assert.deepEqual(tradeSides(t), ["Marcus gets Max Pell", "Dana gets Cole Vance, Ike Brandt", "Marcus adds Rory Hale"]);
  assert.throws(() => normTrade(MGRS, "Marcus", `${TRADE}; Marcus adds <b>`), (e) => e instanceof TradeShapeRefused
    && /<Manager> adds \.\.\./.test(e.message));
});

test("the result card keeps every move line the engine writes (up to 8), as strings", () => {
  const drops = ["Dana drops Ned Ober: the drop that costs him least (Balanced)", "≈ Lou Stam: 0.4% behind, within the noise",
    "Marcus adds Rory Hale: his best free agent (Balanced)", "≈ Abe Kerr: 0.2% behind, within the noise",
    "Marcus's open spot waits for Mon 12-21 (no week-8 add left)"];
  const c = tradeResultCard({ verdict: "answered", summary: "x", result: { card: { head: "Trade priced", from: "from Mon 12-14",
    cols: ["Marcus", "Dana"], sides: ["Marcus gets Max Pell", "Dana gets Cole Vance, Ike Brandt"], drops, rows: [], picks: [],
    foot: [] } } }, TRADE);
  assert.deepEqual(c.trade.drops, drops);
  const many = tradeResultCard({ result: { card: { drops: Array.from({ length: 12 }, (_, i) => `line ${i}`) } } }, TRADE);
  assert.equal(many.trade.drops.length, 8);
  const odd = tradeResultCard({ result: { card: { drops: [{ x: 1 }, 5, "ok"] } } }, TRADE);
  assert.deepEqual(odd.trade.drops, ["", "", "ok"]);
});

// Nick 12-09: the "why" in the small style under the bold move; "≈" and an open spot that waits small.
import { readFileSync } from "node:fs";
test("the move lines: the move bold, its why small; the ≈ line and a waiting spot small (Nick 12-09)", () => {
  const src = readFileSync(new URL("../public/app.js", import.meta.url), "utf8");
  const body = /function moveLineEls\(s\) \{[\s\S]*?\n\}/.exec(src)[0];
  const el = (tag, cls, text) => ({ cls, text });
  const moveLineEls = new Function("el", `${body}; return moveLineEls;`)(el);
  const out = (s) => moveLineEls(s).map((e) => [e.cls, e.text]);
  assert.deepEqual(out("Dana drops Ned Ober: the drop that costs him least (Balanced)"),
    [["mv", "Dana drops Ned Ober"], ["small", "the drop that costs him least (Balanced)"]]);
  assert.deepEqual(out("Dana drops Ned Ober, Lou Stam: the drops that cost him least (Balanced)"),
    [["mv", "Dana drops Ned Ober, Lou Stam"], ["small", "the drops that cost him least (Balanced)"]]);
  assert.deepEqual(out("Marcus adds Abe Kerr: his best free agent (Balanced)"),
    [["mv", "Marcus adds Abe Kerr"], ["small", "his best free agent (Balanced)"]]);
  assert.deepEqual(out("≈ Lou Stam: 0.4% behind, within the noise"), [["small", "≈ Lou Stam: 0.4% behind, within the noise"]]);
  assert.deepEqual(out("Marcus's open spot waits for Mon 12-21 (no week-8 add left)"),
    [["small", "Marcus's open spot waits for Mon 12-21 (no week-8 add left)"]]);
  assert.deepEqual(out("Marcus adds Rory Hale"), [["mv", "Marcus adds Rory Hale"]]);
  assert.deepEqual(out("Dana drops Ned Ober (a protected keeper)"), [["mv", "Dana drops Ned Ober (a protected keeper)"]]);
});
