// GT1: the GM's charts on the chat page (public/charts.js, render.js's placeholders). node --test.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { validate, svg, tableOf, KINDS, MAX_CHARTS, MAX_POINTS, MAX_SERIES } from "../public/charts.js";
import { render, chartBlocks } from "../public/render.js";

const SLOTS = { Marcus: "blue", Tyler: "orange", Dana: "teal", Jordan: "plum" };
const GOOD = {
  bar: { kind: "bar", title: "Keep chances", unit: "%", labels: ["Theo Banks", "Sam Free", "Al Big"],
    series: [{ name: "Keep", values: [56.9, 99.9, 12] }], ref: { value: 50, label: "coin flip" } },
  grouped: { kind: "grouped", title: "Starts by week", labels: ["Marcus", "Tyler", "Dana", "Jordan"],
    series: [{ name: "Wk 8", values: [53, 48, 50, 47] }, { name: "Wk 9", values: [44, 50, 46, 49] }] },
  stacked: { kind: "stacked", title: "Points by source", labels: ["Marcus", "Tyler"],
    series: [{ name: "Keepers", values: [5000, 4000] }, { name: "Draft", values: [3000, 4000] }, { name: "Pickups", values: [1000, 0] }] },
  line: { kind: "line", title: "Title odds", unit: "%", labels: ["Wk 2", "Wk 3", "Wk 4", "Wk 5"],
    series: [{ name: "Marcus", values: [58, 42, null, 22] }, { name: "Tyler", values: [8, 14, 42, 61] }],
    band: { low: [50, 40, null, 20], high: [60, 45, null, 25], label: "range" }, ref: { value: 25, label: "even" } },
  range: { kind: "range", title: "Week 9 win chance", unit: "%", labels: ["+Theo -Sam", "+Al -Bo"], low: [-2, -1], mid: [7.9, 4.5], high: [15, 9] },
  scatter: { kind: "scatter", title: "OVR and POT", points: [{ label: "Theo Banks", x: 95, y: 94 }, { label: "Sam Free", x: 85, y: 78 }],
    x_label: "OVR", y_label: "POT" },
  dumbbell: { kind: "dumbbell", title: "Now and next season", labels: ["Theo Banks", "Sam Free"], from: [95, 80], to: [94, 88],
    from_label: "OVR", to_label: "POT" },
  heat: { kind: "heat", title: "Games by day", rows: ["Theo Banks", "Sam Free"], cols: ["M", "T", "W"],
    cells: [[1, 0, 1], [1, 1, 0]], marked: [1], mark_label: "light" },
  meter: { kind: "meter", title: "Title odds", unit: "%", label: "Marcus", value: 19.2, range: [2.3, 72.9],
    marks: [{ label: "Tyler", value: 72.9 }, { label: "Dana", value: 5.6 }] },
};

const TAGS = /^(svg|\/svg|title|\/title|text|\/text|rect|\/rect|line|\/line|circle|\/circle|polyline|polygon)\b/;

test("every kind validates and draws, in one place (KINDS)", () => {
  assert.deepEqual(Object.keys(KINDS), ["bar", "grouped", "stacked", "line", "range", "scatter", "dumbbell", "heat", "meter"]);
  for (const [k, spec] of Object.entries(GOOD)) {
    const v = validate(spec);
    assert.ok(v.ok, `${k}: ${v.reason}`);
    const s = svg(v.spec, 340, SLOTS);
    assert.match(s, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" class="gm-svg" viewBox="0 0 340 \d+" role="img" aria-label="[^"]+">/);
    for (const t of s.matchAll(/<([^>]*)>/g)) assert.match(t[1], TAGS, `${k}: <${t[1]}>`);
    assert.ok(!/style=|on[a-z]+=|href|javascript:/i.test(s), `${k}: no style, handler or link`);
    assert.ok(s.includes("<title>"), `${k}: values reachable as text`);
    const t = tableOf(v.spec);
    assert.ok(t.rows.length > 0 && t.rows.every((r) => r.length === t.head.length), `${k}: the table`);
  }
});

test("teams draw in their colours where the labels or series are managers; others in neutrals", () => {
  const g = svg(validate(GOOD.grouped).spec, 340, SLOTS);          // series are weeks: neutral
  assert.ok(g.includes("n1") && g.includes("n2") && !g.includes("t-blue"));
  const b = svg(validate({ kind: "bar", labels: ["Marcus", "Tyler"], series: [{ name: "PF", values: [2, 1] }] }).spec, 340, SLOTS);
  assert.ok(b.includes("t-blue") && b.includes("t-orange"));
  const l = svg(validate(GOOD.line).spec, 340, SLOTS);              // series named by managers
  assert.ok(l.includes("gm-l t-blue") && l.includes("gm-l t-orange"));
  const none = svg(validate(GOOD.line).spec, 340, null);
  assert.ok(!none.includes("t-blue"));
  const evil = svg(validate(GOOD.line).spec, 340, { Marcus: 'blue" onload="x' });
  assert.ok(!evil.includes("onload"));                               // a slot is one of four words, or nothing
});

test("bad and too-big specs give a reason, never a chart", () => {
  const bad = [
    [null, /not a chart/], [[], /not a chart/], [{ kind: "pie" }, /unknown kind/], [{ kind: "__proto__" }, /unknown kind/],
    [{ ...GOOD.bar, series: [{ name: "x", values: [1, NaN, 2] }] }, /number/],
    [{ ...GOOD.bar, series: [{ name: "x", values: [1, "2", 3] }] }, /number/],
    [{ ...GOOD.bar, series: [{ name: "x", values: [1, 2] }] }, /2 values for 3 labels/],
    [{ ...GOOD.bar, series: [{ values: [1, 2, 3] }, { values: [1, 2, 3] }] }, /bar takes 1 series/],
    [{ ...GOOD.grouped, series: Array(5).fill({ name: "s", values: [1, 2, 3, 4] }) }, /2 to 4 series/],
    [{ ...GOOD.bar, labels: Array(MAX_POINTS + 1).fill("a"), series: [{ values: Array(MAX_POINTS + 1).fill(1) }] }, /more than 30 labels/],
    [{ ...GOOD.stacked, series: [{ name: "a", values: [1, -1] }, { name: "b", values: [1, 1] }] }, /negative/],
    [{ ...GOOD.range, mid: [20, 4.5] }, /low <= mid <= high/],
    [{ ...GOOD.heat, cells: [[1, 0], [1, 1, 0]] }, /2 values for 3/],
    [{ ...GOOD.heat, cells: [[1.5, 0, 1], [1, 1, 0]] }, /whole numbers/],
    [{ ...GOOD.heat, rows: Array(9).fill("r"), cells: Array(9).fill([1, 1, 1]) }, /more than 8 rows/],
    [{ ...GOOD.meter, value: 120 }, /outside/],
    [{ ...GOOD.meter, marks: Array(5).fill({ label: "a", value: 1 }) }, /at most 4/],
    [{ ...GOOD.scatter, points: [{ label: "a", x: 1 }] }, /\.y must be a number/],
    [{ ...GOOD.line, series: [{ name: "a", values: [null, null, null, null] }] }, /no values/],
    [{ ...GOOD.bar, labels: [{ toString: () => "<b>" }, "b", "c"] }, /must be text/],
    [{ ...GOOD.bar, ref: { value: Infinity } }, /number/],
    [{ ...GOOD.bar, series: [{ values: [1, 2, 1e12] }] }, /number/],
  ];
  for (const [spec, why] of bad) {
    const v = validate(spec);
    assert.equal(v.ok, false, JSON.stringify(spec)?.slice(0, 80));
    assert.match(v.reason, why);
  }
  assert.equal(MAX_CHARTS, 2); assert.equal(MAX_SERIES, 4);
});

test("labels are cut and cleaned; bar sorts high to low unless told not to", () => {
  const v = validate({ kind: "bar", title: "t".repeat(200), labels: ["x".repeat(60), "b\nc", 3],
    series: [{ name: "n", values: [1, 3, 2] }] }).spec;
  assert.equal(v.title.length, 70);
  assert.deepEqual(v.labels.map((l) => l.length <= 24), [true, true, true]);
  assert.deepEqual(v.series[0].values, [3, 2, 1]);
  assert.equal(v.labels[0], "b c");
  const keep = validate({ ...GOOD.bar, sort: "none" }).spec;
  assert.deepEqual(keep.series[0].values, [56.9, 99.9, 12]);
});

test("svg: 2,000 random labels never make markup of their own", () => {
  const parts = ["<", ">", "&", '"', "'", "</text>", "<script>", "onload=", "a", " ", "…", "&amp;", "]]>", "<!--", "\\", "é"];
  let seed = 11;
  const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  const word = () => { let s = ""; for (let i = 0; i < 1 + Math.floor(rnd() * 8); i++) s += parts[Math.floor(rnd() * parts.length)]; return s; };
  for (let n = 0; n < 2000; n++) {
    const kind = Object.keys(GOOD)[n % 9];
    const spec = structuredClone(GOOD[kind]);
    spec.title = word();
    if (spec.labels) spec.labels = spec.labels.map(word);
    if (spec.series) spec.series.forEach((s) => (s.name = word()));
    if (spec.points) spec.points.forEach((p) => (p.label = word()));
    if (spec.rows) { spec.rows = spec.rows.map(word); spec.cols = spec.cols.map(word); }
    if (spec.marks) spec.marks.forEach((m) => (m.label = word()));
    for (const k of ["unit", "x_label", "y_label", "from_label", "to_label", "label", "mark_label"]) if (k in spec) spec[k] = word().slice(0, 10);
    const v = validate(spec);
    assert.ok(v.ok, `${kind}: ${v.reason}`);
    const s = svg(v.spec, 300 + (n % 200), SLOTS);
    for (const t of s.matchAll(/<([^>]*)>/g)) assert.match(t[1], TAGS, JSON.stringify(spec).slice(0, 120));
    assert.ok(!/<script|<!--|<img/i.test(s), "escaped");
    const text = s.replace(/<[^>]*>/g, "");
    assert.ok(!/[<>]/.test(text), `a raw bracket: ${text.slice(0, 80)}`);
  }
});

test("render: a chart block is a fixed empty figure; its JSON never reaches the HTML", () => {
  const t = 'Here:\n```chart\n{"kind":"bar","title":"<img src=x onerror=1>"}\n```\nThen **bold**.\n```chart\n{"kind":"line"';
  assert.equal(render(t), '<p>Here:</p><figure class="gmchart"></figure><p>Then <b>bold</b>.</p><figure class="gmchart"></figure>');
  assert.deepEqual(chartBlocks(t), [{ json: '{"kind":"bar","title":"<img src=x onerror=1>"}', closed: true },
    { json: '{"kind":"line"', closed: false }]);
  assert.equal(render("a\u0001chart\u0001b"), "<p>achartb</p>");     // the slot marker can't be smuggled in
  assert.equal(render("```js\nx\n```"), "<p>```js<br>x<br>```</p>");   // other fences stay text, as before
  assert.equal(render("1. a\n```chart\n{}\n```\n2. b"), '<ol><li>a</li></ol><figure class="gmchart"></figure><p>2. b</p>');
});

test("app.js draws charts by parsing our own SVG string, never innerHTML, and reads the page's slots", () => {
  const js = readFileSync(new URL("../public/app.js", import.meta.url), "utf8");
  const inner = [...js.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)].map((m) => m[1].trim());
  assert.deepEqual([...new Set(inner)], ["render(text)", "render(answer)"]);
  assert.match(js, /new DOMParser\(\)\.parseFromString\(chartSvg\(c, width, slots\), "image\/svg\+xml"\)/);
  assert.match(js, /A chart couldn't be drawn: \$\{why\}\./);
  assert.match(js, /import \{ validate, svg as chartSvg, tableOf, MAX_CHARTS \} from "\.\/charts\.js"/);
  const css = readFileSync(new URL("../public/app.css", import.meta.url), "utf8");
  for (const c of [".t-blue", ".t-orange", ".t-teal", ".t-plum", ".gm-f", ".gm-l", ".gmdata"]) assert.ok(css.includes(c), c);
});
