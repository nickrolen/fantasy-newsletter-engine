// Charts in the GM's answers (GT1; claude/GM_TOOLS_DESIGN_2026-12-02.md s.5). The GM writes a fenced block
// whose info string is "chart", holding JSON; the page validates it here and draws it with this file's own
// code, in the hub's colours. The model never writes markup: every label is escaped into an SVG string built
// here, colours are classes (app.css; the page's CSP allows no style attributes), and a bad block becomes
// "A chart couldn't be drawn" with the reason.
//
// ONE PLACE defines the kinds (KINDS, below) and their fields; src/prompt.js teaches the GM the same.
//   common    {kind, title, unit?, note?}            unit: "%", "pts", "games" ... (shown after values)
//   bar       labels[n], series[1]{name, values[n]}, ref?{value, label}, sort? "desc" (default) | "asc" | "none"
//   grouped   labels[n], series[2-4]                  side by side per label
//   stacked   labels[n], series[2-4] (values >= 0)    parts of each bar's whole
//   line      labels[n] (x), series[1-4] (null = a gap), band?{low[n], high[n], label}, ref?
//   range     labels[n], low[n], mid[n], high[n]      low <= mid <= high per row
//   scatter   points[n]{label, x, y}, x_label, y_label
//   dumbbell  labels[n], from[n], to[n], from_label, to_label
//   heat      rows[<=8], cols[<=14], cells[rows][cols] (0-20), marked?[col indexes], mark_label?
//   meter     value, min? (0), max? (100), range?[lo, hi] (the league's), marks?[<=4]{label, value}
// Limits: at most MAX_CHARTS an answer, MAX_SERIES series, MAX_POINTS points each, short labels.
//
//   validate(spec) -> {ok: true, spec} | {ok: false, reason}     pure
//   svg(spec, width, slots) -> string                               pure; spec as validate returned it
//   tableOf(spec) -> {head, rows, foot}                             every value as text (under the chart);
//                                                                   foot: the reference line [[label, value]]
//   refText(ref, unit) -> string    a ref's words: its label, plus its value unless the label already says it
//   refSpot(w, yRef, frame, marks) -> {x, y, anchor} | null          clear space for a line chart's ref label

import { num1, isCountUnit, MINUS } from "./numfmt.js";

export const MAX_CHARTS = 2, MAX_SERIES = 4, MAX_POINTS = 30, LABEL = 24, TITLE = 70, UNIT = 12;

export const KINDS = {
  bar: { series: [1, 1] },
  grouped: { series: [2, 4] },
  stacked: { series: [2, 4] },
  line: { series: [1, 4] },
  range: {},
  scatter: {},
  dumbbell: {},
  heat: {},
  meter: {},
};

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ESC[c]);

class Bad extends Error {}
const bad = (r) => { throw new Bad(r); };

function text(v, max, what) {
  if (v === undefined || v === null) return "";
  if (typeof v !== "string" && typeof v !== "number") bad(`${what} must be text`);
  // control characters out; one line
  const s = String(v).replace(/[\u0000-\u001f\u007f\u2028\u2029]/g, " ").replace(/\s+/g, " ").trim();
  return s.length > max ? s.slice(0, max - 1) + "…" : s;
}

function num(v, what, nullable = false) {
  if (v === null && nullable) return null;
  if (typeof v !== "number" || !Number.isFinite(v) || Math.abs(v) > 1e9) bad(`${what} must be a number`);
  return v;
}

function nums(a, n, what, nullable = false) {
  if (!Array.isArray(a)) bad(`${what} must be a list of numbers`);
  if (n !== undefined && a.length !== n) bad(`${what} has ${a.length} values for ${n} labels`);
  if (a.length > MAX_POINTS) bad(`${what} has more than ${MAX_POINTS} values`);
  return a.map((v, i) => num(v, `${what}[${i + 1}]`, nullable));
}

function labels(a, what = "labels", max = MAX_POINTS) {
  if (!Array.isArray(a) || !a.length) bad(`${what} must be a list`);
  if (a.length > max) bad(`more than ${max} ${what}`);
  return a.map((v) => text(v, LABEL, what));
}

export function validate(spec) {
  try {
    if (!spec || typeof spec !== "object" || Array.isArray(spec)) bad("not a chart object");
    const kind = spec.kind;
    if (typeof kind !== "string" || !Object.hasOwn(KINDS, kind)) bad(`unknown kind ${JSON.stringify(String(kind)).slice(0, 30)}`);
    const out = { kind, title: text(spec.title, TITLE, "title"), unit: text(spec.unit, UNIT, "unit"),
      note: text(spec.note, 120, "note") };
    const k = KINDS[kind];
    if (k.series) {
      out.labels = labels(spec.labels);
      const n = out.labels.length;
      if (!Array.isArray(spec.series)) bad("series must be a list");
      const [lo, hi] = k.series;
      if (spec.series.length < lo || spec.series.length > hi) bad(`${kind} takes ${lo === hi ? lo : `${lo} to ${hi}`} series`);
      if (spec.series.length > MAX_SERIES) bad(`more than ${MAX_SERIES} series`);
      out.series = spec.series.map((s, i) => {
        if (!s || typeof s !== "object") bad("a series must be an object");
        return { name: text(s.name, LABEL, "series name") || `Series ${i + 1}`,
          values: nums(s.values, n, `series ${i + 1}`, kind === "line") };
      });
      if (kind === "stacked" && out.series.some((s) => s.values.some((v) => v < 0))) bad("stacked parts can't be negative");
      if (kind === "line" && out.series.every((s) => s.values.every((v) => v === null))) bad("the line has no values");
      if (spec.ref !== undefined && spec.ref !== null) {
        if (typeof spec.ref !== "object") bad("ref must be {value, label}");
        out.ref = { value: num(spec.ref.value, "ref.value"), label: text(spec.ref.label, LABEL, "ref.label") };
      }
      if (kind === "bar") {
        const sort = spec.sort === undefined ? "desc" : spec.sort;
        if (!["desc", "asc", "none"].includes(sort)) bad("sort is desc, asc or none");
        if (sort !== "none") {
          const idx = out.labels.map((_, i) => i).sort((a, b) => (sort === "desc" ? -1 : 1) * (out.series[0].values[a] - out.series[0].values[b]));
          out.labels = idx.map((i) => out.labels[i]);
          out.series[0].values = idx.map((i) => out.series[0].values[i]);
        }
      }
      if (kind === "line" && spec.band !== undefined && spec.band !== null) {
        if (typeof spec.band !== "object") bad("band must be {low, high}");
        out.band = { low: nums(spec.band.low, n, "band.low", true), high: nums(spec.band.high, n, "band.high", true),
          label: text(spec.band.label, LABEL, "band.label") };
      }
    } else if (kind === "range") {
      out.labels = labels(spec.labels);
      const n = out.labels.length;
      out.low = nums(spec.low, n, "low"); out.mid = nums(spec.mid, n, "mid"); out.high = nums(spec.high, n, "high");
      out.labels.forEach((l, i) => { if (!(out.low[i] <= out.mid[i] && out.mid[i] <= out.high[i])) bad(`${l}: low <= mid <= high`); });
    } else if (kind === "scatter") {
      if (!Array.isArray(spec.points) || !spec.points.length) bad("points must be a list");
      if (spec.points.length > MAX_POINTS) bad(`more than ${MAX_POINTS} points`);
      out.points = spec.points.map((p, i) => {
        if (!p || typeof p !== "object") bad("a point is {label, x, y}");
        return { label: text(p.label, LABEL, "point label"), x: num(p.x, `point ${i + 1}.x`), y: num(p.y, `point ${i + 1}.y`) };
      });
      out.x_label = text(spec.x_label, LABEL, "x_label"); out.y_label = text(spec.y_label, LABEL, "y_label");
    } else if (kind === "dumbbell") {
      out.labels = labels(spec.labels);
      const n = out.labels.length;
      out.from = nums(spec.from, n, "from"); out.to = nums(spec.to, n, "to");
      out.from_label = text(spec.from_label, LABEL, "from_label") || "Before";
      out.to_label = text(spec.to_label, LABEL, "to_label") || "After";
    } else if (kind === "heat") {
      out.rows = labels(spec.rows, "rows", 8);
      out.cols = labels(spec.cols, "cols", 14);
      if (!Array.isArray(spec.cells) || spec.cells.length !== out.rows.length) bad("cells must have one list per row");
      out.cells = spec.cells.map((r, i) => {
        const v = nums(r, out.cols.length, `cells row ${i + 1}`);
        if (v.some((x) => !Number.isInteger(x) || x < 0 || x > 20)) bad("cells are whole numbers 0 to 20");
        return v;
      });
      const mk = spec.marked === undefined || spec.marked === null ? [] : spec.marked;
      if (!Array.isArray(mk) || mk.some((x) => !Number.isInteger(x) || x < 0 || x >= out.cols.length)) bad("marked is a list of column numbers (from 0)");
      out.marked = [...new Set(mk)];
      out.mark_label = text(spec.mark_label, 12, "mark_label") || "marked";
    } else if (kind === "meter") {
      out.min = spec.min === undefined ? 0 : num(spec.min, "min");
      out.max = spec.max === undefined ? 100 : num(spec.max, "max");
      if (!(out.max > out.min)) bad("max must be above min");
      out.value = num(spec.value, "value");
      const inside = (v) => v >= out.min && v <= out.max;
      if (!inside(out.value)) bad("value is outside min to max");
      if (spec.range !== undefined && spec.range !== null) {
        const r = nums(spec.range, 2, "range");
        if (!(r[0] <= r[1]) || !inside(r[0]) || !inside(r[1])) bad("range is [low, high] inside min to max");
        out.range = r;
      }
      const marks = spec.marks === undefined || spec.marks === null ? [] : spec.marks;
      if (!Array.isArray(marks) || marks.length > 4) bad("at most 4 marks");
      out.marks = marks.map((m) => {
        if (!m || typeof m !== "object") bad("a mark is {label, value}");
        const v = num(m.value, "mark value");
        if (!inside(v)) bad("a mark is outside min to max");
        return { label: text(m.label, LABEL, "mark label"), value: v };
      });
      out.label = text(spec.label, LABEL, "label");
    }
    return { ok: true, spec: out };
  } catch (e) {
    if (e instanceof Bad) return { ok: false, reason: e.message };
    return { ok: false, reason: "it isn't a chart this page can draw" };
  }
}

// ------------------------------------------------------------------ drawing

export function fmt(v, unit = "") {
  if (v === null || v === undefined) return "—";
  // DEC1: one decimal (public/numfmt.js, the GM's one format); a count's unit ("games") keeps its whole number
  const s = isCountUnit(unit) && Number.isInteger(Number(v)) ? Number(v).toLocaleString("en-US").replace("-", MINUS)
    : num1(v);
  return unit ? (unit === "%" ? s + "%" : `${s} ${unit}`) : s;
}

// GC1 (12-02): "season avg 40.1 40.1 pts" -> "season avg 40.1". A label already says its value when the
// number appears in it as written, at the chart's precision (fmt) or with its unit, as a number of its own
// (not inside 140.1 or 40.15).
function saysValue(label, v) {
  const forms = new Set();
  for (const f of [String(v), fmt(v), v.toFixed(1), v.toFixed(2)]) {
    forms.add(f); forms.add(f.replace("−", "-")); forms.add(f.replace(/^-/, "−")); forms.add(f.replace(/,/g, ""));
  }
  const re = (f) => new RegExp(`(^|[^0-9.,])${f.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![0-9]|[.,][0-9])`);
  return [...forms].some((f) => f && re(f).test(label));
}

export function refText(ref, unit = "") {
  const label = String(ref?.label || "").trim();
  const val = fmt(ref.value, unit);
  if (!label) return val;
  return saysValue(label, ref.value) ? label : `${label} ${val}`;
}

// Clear space for a ref label of width w beside a horizontal line at yRef: above it on the right, then
// below it on the right, then the same on the left; never over a mark (points {x, y, r} and line
// segments {x1, y1, x2, y2}) and inside the plot. null: no room (the Numbers table has it).
export function refSpot(w, yRef, F, marks) {
  const PAD = 2.5, ASC = 9, DESC = 3;
  const hits = (b) => marks.some((m) => {
    if (m.r !== undefined) {
      const cx = Math.max(b.x0, Math.min(m.x, b.x1)), cy = Math.max(b.y0, Math.min(m.y, b.y1));
      return (cx - m.x) ** 2 + (cy - m.y) ** 2 < (m.r + PAD) ** 2;
    }
    const n = Math.max(2, Math.ceil(Math.hypot(m.x2 - m.x1, m.y2 - m.y1) / 1.5));
    for (let k = 0; k <= n; k++) {
      const x = m.x1 + ((m.x2 - m.x1) * k) / n, y = m.y1 + ((m.y2 - m.y1) * k) / n;
      if (x > b.x0 - PAD && x < b.x1 + PAD && y > b.y0 - PAD && y < b.y1 + PAD) return true;
    }
    return false;
  });
  // baselines: above, the text's bottom clears a point on the line (r 3) by the pad; below, its top does
  for (const [side, dy] of [["R", -10], ["R", 16], ["L", -10], ["L", 16]]) {
    const anchor = side === "R" ? "end" : "start";
    const x = side === "R" ? F.R : F.L + 4, y = yRef + dy;
    const b = { x0: side === "R" ? x - w : x, x1: side === "R" ? x : x + w, y0: y - ASC, y1: y + DESC };
    if (b.y0 < F.T - 4 || b.y1 > F.B + 4 || b.x0 < F.L) continue;
    if (!hits(b)) return { x, y, anchor };
  }
  return null;
}
const textW = (s, size) => Math.ceil(String(s).length * size * 0.58) + 2;

const NEUTRAL = ["n1", "n2", "n3", "n4"];
function colour(name, i, slots) {
  const s = slots && Object.hasOwn(slots, name) ? slots[name] : null;
  return /^(blue|orange|teal|plum)$/.test(s || "") ? `t-${s}` : NEUTRAL[i % NEUTRAL.length];
}
const byLabel = (spec, slots) => (spec.labels || []).some((l) => slots && Object.hasOwn(slots, l));

function fit(s, px, size = 12) {
  const max = Math.max(3, Math.floor(px / (size * 0.56)));
  return s.length > max ? s.slice(0, max - 1) + "…" : s;
}

function tick(lo, hi, n = 4) {
  if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / n, p = 10 ** Math.floor(Math.log10(raw)), m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
  const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step;
  const t = [];
  for (let v = a; v <= b + step / 2; v += step) t.push(Math.round(v / step) * step);
  return { lo: a, hi: b, ticks: t };
}

const T = (x, y, s, cls, anchor = "start", size) => `<text x="${r1(x)}" y="${r1(y)}" class="${cls}"`
  + (anchor !== "start" ? ` text-anchor="${anchor}"` : "") + (size ? ` font-size="${size}"` : "") + `>${esc(s)}</text>`;
const r1 = (v) => Math.round(v * 10) / 10;
const title = (s) => `<title>${esc(s)}</title>`;

function legend(items, W) {               // [[name, cls, shape]] -> {svg, h}
  let x = 0, y = 12, out = "";
  for (const [name, cls, shape] of items) {
    const w = Math.min(W, 18 + name.length * 6.8 + 12);
    if (x > 0 && x + w > W) { x = 0; y += 18; }
    out += shape === "ring" ? `<circle cx="${r1(x + 6)}" cy="${y - 4}" r="4.5" class="gm-ring ${cls}"/>`
      : `<rect x="${r1(x)}" y="${y - 9}" width="12" height="10" rx="2" class="gm-f ${cls}"/>`;
    out += T(x + 17, y, fit(name, W - x - 17, 12), "gm-t");
    x += w;
  }
  return { svg: out, h: y + 8 };
}

function rowsChart(spec, W, slots, draw, VW = 56, texts = []) {
  // label | marks | value: rows chart frame (bar, grouped, stacked, range, dumbbell); the value column fits
  // its longest value text (about 7 px a character at 12 px)
  VW = Math.max(VW, ...texts.map((t) => Math.ceil(String(t).length * 7.2) + 4));
  const LW = Math.min(Math.round(W * 0.34), 124), X0 = LW + 8, X1 = W - VW - 6;
  return draw({ LW, X0, X1, VW });
}

function hbar(spec, W, slots) {
  const vals = spec.series[0].values, unit = spec.unit;
  const per = byLabel(spec, slots);
  return rowsChart(spec, W, slots, ({ LW, X0, X1 }) => {
    const all = [...vals, 0, ...(spec.ref ? [spec.ref.value] : [])];
    const lo = Math.min(...all), hi = Math.max(...all);
    const x = (v) => X0 + ((v - lo) / ((hi - lo) || 1)) * (X1 - X0);
    const top = spec.ref ? 16 : 2, RH = 24;
    let s = "";
    vals.forEach((v, i) => {
      const y = top + i * RH, a = Math.min(x(0), x(v)), b = Math.max(x(0), x(v));
      const cls = per ? colour(spec.labels[i], 0, slots) : "n1";
      s += T(LW, y + 15, fit(spec.labels[i], LW), "gm-t", "end");
      s += `<rect x="${r1(a)}" y="${y + 5}" width="${r1(Math.max(1, b - a))}" height="14" rx="2" class="gm-f ${cls}">`
        + title(`${spec.labels[i]}: ${fmt(v, unit)}`) + "</rect>";
      s += T(W - 2, y + 16, fmt(v, unit), "gm-v", "end");
    });
    const h = top + vals.length * RH + 4;
    if (lo < 0) s += `<line x1="${r1(x(0))}" x2="${r1(x(0))}" y1="${top}" y2="${h - 2}" class="gm-axis"/>`;
    if (spec.ref) {
      const rx = x(spec.ref.value);
      s += `<line x1="${r1(rx)}" x2="${r1(rx)}" y1="${top - 2}" y2="${h - 2}" class="gm-ref">`
        + title(`${spec.ref.label || "Reference"}: ${fmt(spec.ref.value, unit)}`) + "</line>";
      s += T(Math.min(Math.max(rx, X0 + 30), X1 - 30), 11, refText(spec.ref, unit), "gm-r", "middle", 11);
    }
    return { body: s, h };
  }, 56, vals.map((v) => fmt(v, unit)));
}

function hgroup(spec, W, slots, stacked) {
  const unit = spec.unit, k = spec.series.length;
  const lg = legend(spec.series.map((s, i) => [s.name, colour(s.name, i, slots)]), W);
  return rowsChart(spec, W, slots, ({ LW, X0, X1 }) => {
    const totals = spec.labels.map((_, i) => spec.series.reduce((a, s) => a + s.values[i], 0));
    const all = stacked ? [0, ...totals] : [0, ...spec.series.flatMap((s) => s.values), ...(spec.ref ? [spec.ref.value] : [])];
    const lo = Math.min(...all), hi = Math.max(...all);
    const x = (v) => X0 + ((v - lo) / ((hi - lo) || 1)) * (X1 - X0);
    const top = lg.h + 4, GH = stacked ? 24 : k * 12 + 12;
    let s = lg.svg;
    spec.labels.forEach((lab, i) => {
      const y = top + i * GH;
      s += T(LW, y + (stacked ? 15 : GH / 2 + 3), fit(lab, LW), "gm-t", "end");
      if (stacked) {
        let acc = 0;
        spec.series.forEach((se, j) => {
          const v = se.values[i], a = x(acc), b = x(acc + v);
          acc += v;
          if (v > 0) s += `<rect x="${r1(a)}" y="${y + 5}" width="${r1(Math.max(0.5, b - a))}" height="14" class="gm-f gm-seg ${colour(se.name, j, slots)}">`
            + title(`${lab} · ${se.name}: ${fmt(v, unit)}`) + "</rect>";
        });
        s += T(W - 2, y + 16, fmt(totals[i], unit), "gm-v", "end");
      } else {
        spec.series.forEach((se, j) => {
          const v = se.values[i], a = Math.min(x(0), x(v)), b = Math.max(x(0), x(v)), yy = y + 5 + j * 12;
          s += `<rect x="${r1(a)}" y="${yy}" width="${r1(Math.max(1, b - a))}" height="10" rx="2" class="gm-f ${colour(se.name, j, slots)}">`
            + title(`${lab} · ${se.name}: ${fmt(v, unit)}`) + "</rect>";
          s += T(W - 2, yy + 9, fmt(v, unit), "gm-v", "end", 10);
        });
      }
    });
    const h = top + spec.labels.length * GH + 2;
    if (!stacked && spec.ref) {
      const rx = x(spec.ref.value);
      s += `<line x1="${r1(rx)}" x2="${r1(rx)}" y1="${top}" y2="${h}" class="gm-ref">` + title(`${spec.ref.label || "Reference"}: ${fmt(spec.ref.value, unit)}`) + "</line>";
    }
    return { body: s, h };
  }, 56, stacked ? spec.labels.map((_, i) => fmt(spec.series.reduce((a, se) => a + se.values[i], 0), unit))
    : spec.series.flatMap((se) => se.values.map((v) => fmt(v, unit))));
}

function plotFrame(W, H, lgH, xs, ys, xl, yl) {
  // axes area: left for y ticks, bottom for x labels
  return { L: 40, R: W - 10, T: lgH + 8, B: H - 22 };
}

function line(spec, W, slots) {
  const unit = spec.unit, n = spec.labels.length;
  const lg = legend([...spec.series.map((s, i) => [s.name, colour(s.name, i, slots)]),
    ...(spec.band ? [[spec.band.label || "range", "gm-bandkey"]] : [])], W);
  const H = lg.h + 190;
  const vals = [...spec.series.flatMap((s) => s.values), ...(spec.band ? [...spec.band.low, ...spec.band.high] : []),
    ...(spec.ref ? [spec.ref.value] : [])].filter((v) => v !== null);
  const tk = tick(Math.min(...vals), Math.max(...vals));
  const F = plotFrame(W, H, lg.h);
  const x = (i) => (n === 1 ? (F.L + F.R) / 2 : F.L + (i / (n - 1)) * (F.R - F.L));
  const y = (v) => F.B - ((v - tk.lo) / ((tk.hi - tk.lo) || 1)) * (F.B - F.T);
  let s = lg.svg;
  for (const t of tk.ticks) {
    s += `<line x1="${F.L}" x2="${F.R}" y1="${r1(y(t))}" y2="${r1(y(t))}" class="gm-grid"/>`;
    s += T(F.L - 4, y(t) + 4, fmt(t), "gm-k", "end", 11);
  }
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((F.R - F.L) / 52))));
  spec.labels.forEach((l, i) => {
    if (i % every === 0 || i === n - 1) s += T(x(i), H - 6, fit(l, 56, 11), "gm-k", "middle", 11);
  });
  if (spec.band) {
    const up = [], down = [];
    spec.labels.forEach((_, i) => {
      if (spec.band.low[i] !== null && spec.band.high[i] !== null) { up.push(`${r1(x(i))},${r1(y(spec.band.high[i]))}`); down.unshift(`${r1(x(i))},${r1(y(spec.band.low[i]))}`); }
    });
    if (up.length > 1) s += `<polygon points="${up.concat(down).join(" ")}" class="gm-band"/>`;
  }
  if (spec.ref) {
    s += `<line x1="${F.L}" x2="${F.R}" y1="${r1(y(spec.ref.value))}" y2="${r1(y(spec.ref.value))}" class="gm-ref">`
      + title(`${spec.ref.label || "Reference"}: ${fmt(spec.ref.value, unit)}`) + "</line>";
    // its label goes in clear space, never over a mark (GC1, 12-02); no room: the Numbers table has it
    const marks = [];
    spec.series.forEach((se) => {
      let prev = null;
      se.values.forEach((v, i) => {
        if (v === null) { prev = null; return; }
        const p = { x: x(i), y: y(v) };
        marks.push({ ...p, r: 3 });
        if (prev) marks.push({ x1: prev.x, y1: prev.y, x2: p.x, y2: p.y });
        prev = p;
      });
    });
    const words = refText(spec.ref, unit);
    const at = refSpot(textW(words, 11), y(spec.ref.value), F, marks);
    if (at) s += T(at.x, at.y, words, "gm-r", at.anchor, 11);
  }
  spec.series.forEach((se, j) => {
    const cls = colour(se.name, j, slots);
    let seg = [];
    const flush = () => { if (seg.length > 1) s += `<polyline points="${seg.join(" ")}" class="gm-l ${cls}"/>`; seg = []; };
    se.values.forEach((v, i) => { if (v === null) flush(); else seg.push(`${r1(x(i))},${r1(y(v))}`); });
    flush();
    se.values.forEach((v, i) => {
      if (v !== null) s += `<circle cx="${r1(x(i))}" cy="${r1(y(v))}" r="3" class="gm-f ${cls}">` + title(`${se.name}, ${spec.labels[i]}: ${fmt(v, unit)}`) + "</circle>";
    });
  });
  return { body: s, h: H };
}

function range(spec, W, slots) {
  const unit = spec.unit, per = byLabel(spec, slots);
  const rtext = (i) => `${fmt(spec.mid[i])} (${fmt(spec.low[i])} to ${fmt(spec.high[i])})`;
  return rowsChart(spec, W, slots, ({ LW, X0, X1 }) => {
    const lo = Math.min(...spec.low), hi = Math.max(...spec.high);
    const x = (v) => X0 + ((v - lo) / ((hi - lo) || 1)) * (X1 - X0);
    let s = "";
    const RH = 26;
    spec.labels.forEach((l, i) => {
      const y = 2 + i * RH + 13, cls = per ? colour(l, 0, slots) : "n1";
      s += T(LW, y + 4, fit(l, LW), "gm-t", "end");
      s += `<line x1="${r1(x(spec.low[i]))}" x2="${r1(x(spec.high[i]))}" y1="${y}" y2="${y}" class="gm-rg ${cls}">`
        + title(`${l}: ${fmt(spec.low[i], unit)} to ${fmt(spec.high[i], unit)}`) + "</line>";
      s += `<circle cx="${r1(x(spec.mid[i]))}" cy="${y}" r="4.5" class="gm-f ${cls}">` + title(`${l}: expected ${fmt(spec.mid[i], unit)}`) + "</circle>";
      s += T(W - 2, y + 4, rtext(i), "gm-v", "end", 11);
    });
    if (lo < 0 && hi > 0) s += `<line x1="${r1(x(0))}" x2="${r1(x(0))}" y1="2" y2="${2 + spec.labels.length * RH}" class="gm-axis"/>`;
    return { body: s, h: 4 + spec.labels.length * RH };
  }, 60, spec.labels.map((_, i) => rtext(i)));
}

function dumbbell(spec, W, slots) {
  const unit = spec.unit, per = byLabel(spec, slots);
  const lg = legend([[spec.from_label, "n2", "ring"], [spec.to_label, "n1"]], W);
  return rowsChart(spec, W, slots, ({ LW, X0, X1 }) => {
    const all = [...spec.from, ...spec.to], lo = Math.min(...all), hi = Math.max(...all);
    const pad = (hi - lo) * 0.05 || 1;
    const x = (v) => X0 + ((v - lo + pad) / ((hi - lo + 2 * pad) || 1)) * (X1 - X0);
    let s = lg.svg;
    const RH = 26, top = lg.h + 2;
    spec.labels.forEach((l, i) => {
      const y = top + i * RH + 13, cls = per ? colour(l, 0, slots) : "n1";
      s += T(LW, y + 4, fit(l, LW), "gm-t", "end");
      s += `<line x1="${r1(x(spec.from[i]))}" x2="${r1(x(spec.to[i]))}" y1="${y}" y2="${y}" class="gm-db"/>`;
      s += `<circle cx="${r1(x(spec.from[i]))}" cy="${y}" r="4.5" class="gm-ring n2">` + title(`${l}, ${spec.from_label}: ${fmt(spec.from[i], unit)}`) + "</circle>";
      s += `<circle cx="${r1(x(spec.to[i]))}" cy="${y}" r="5" class="gm-f ${cls}">` + title(`${l}, ${spec.to_label}: ${fmt(spec.to[i], unit)}`) + "</circle>";
      s += T(W - 2, y + 4, `${fmt(spec.from[i])} → ${fmt(spec.to[i])}`, "gm-v", "end", 11);
    });
    return { body: s, h: top + spec.labels.length * RH + 2 };
  }, 76);
}

function scatter(spec, W) {
  const H = 240, F = { L: 40, R: W - 12, T: 28, B: H - 30 };
  const tx = tick(Math.min(...spec.points.map((p) => p.x)), Math.max(...spec.points.map((p) => p.x)));
  const ty = tick(Math.min(...spec.points.map((p) => p.y)), Math.max(...spec.points.map((p) => p.y)));
  const x = (v) => F.L + ((v - tx.lo) / ((tx.hi - tx.lo) || 1)) * (F.R - F.L);
  const y = (v) => F.B - ((v - ty.lo) / ((ty.hi - ty.lo) || 1)) * (F.B - F.T);
  let s = "";
  for (const t of ty.ticks) { s += `<line x1="${F.L}" x2="${F.R}" y1="${r1(y(t))}" y2="${r1(y(t))}" class="gm-grid"/>` + T(F.L - 4, y(t) + 4, fmt(t), "gm-k", "end", 11); }
  for (const t of tx.ticks) s += T(x(t), F.B + 14, fmt(t), "gm-k", "middle", 11);
  if (spec.x_label) s += T(F.R, H - 2, spec.x_label, "gm-t", "end", 11);
  if (spec.y_label) s += T(F.L - 36, 12, spec.y_label, "gm-t", "start", 11);
  // labels: one that would overlap a point or another label moves below its point, else is left to the table
  const dots = spec.points.map((p) => ({ x0: x(p.x) - 5, x1: x(p.x) + 5, y0: y(p.y) - 5, y1: y(p.y) + 5 }));
  const placed = [];
  const clear = (b, own) => [...dots.filter((_, j) => j !== own), ...placed]
    .every((q) => b.x1 < q.x0 || b.x0 > q.x1 || b.y1 < q.y0 || b.y0 > q.y1);
  spec.points.forEach((p) => {
    s += `<circle cx="${r1(x(p.x))}" cy="${r1(y(p.y))}" r="4" class="gm-f n1">` + title(`${p.label}: ${spec.x_label || "x"} ${fmt(p.x)}, ${spec.y_label || "y"} ${fmt(p.y)}`) + "</circle>";
  });
  spec.points.forEach((p, j) => {
    const px = x(p.x), py = y(p.y), right = px < (F.L + F.R) / 2;
    const lab = fit(p.label, 90, 10), w = lab.length * 5.8;
    for (const dy of [-6, 15]) {
      const x0 = right ? px + 6 : px - 6 - w, b = { x0, x1: x0 + w, y0: py + dy - 9, y1: py + dy + 1 };
      if (b.x0 >= 0 && b.x1 <= W && b.y0 >= 0 && b.y1 <= H && clear(b, j)) {
        placed.push(b);
        s += T(px + (right ? 6 : -6), py + dy, lab, "gm-p", right ? "start" : "end", 10);
        break;
      }
    }
  });
  return { body: s, h: H };
}

function heat(spec, W) {
  const LW = Math.min(Math.round(W * 0.3), 110), n = spec.cols.length;
  const cw = (W - LW - 6) / n, ch = 24, top = 20 + (spec.marked.length ? 12 : 0);
  const max = Math.max(1, ...spec.cells.flat());
  let s = "";
  spec.cols.forEach((c, j) => {
    s += T(LW + 6 + (j + 0.5) * cw, 12, fit(c, cw + 4, 11), "gm-k", "middle", 11);
    if (spec.marked.includes(j)) s += T(LW + 6 + (j + 0.5) * cw, 24, fit(spec.mark_label, cw + 6, 9), "gm-m", "middle", 9);
  });
  spec.rows.forEach((r, i) => {
    const y = top + i * ch;
    s += T(LW, y + 16, fit(r, LW), "gm-t", "end");
    spec.cells[i].forEach((v, j) => {
      const b = v === 0 ? 1 : Math.min(4, 1 + Math.ceil((v / max) * 3));
      const x = LW + 6 + j * cw;
      s += `<rect x="${r1(x + 1)}" y="${y + 1}" width="${r1(cw - 2)}" height="${ch - 2}" rx="2" class="gm-h${b}">`
        + title(`${r}, ${spec.cols[j]}: ${v}${spec.unit ? " " + spec.unit : ""}`) + "</rect>";
      s += T(x + cw / 2, y + 16, String(v), b >= 3 ? "gm-hv gm-hvd" : "gm-hv", "middle", 11);
    });
  });
  return { body: s, h: top + spec.rows.length * ch + 2 };
}

function meter(spec, W, slots) {
  const L = 8, R = W - 8, y = 30, unit = spec.unit;
  const x = (v) => L + ((v - spec.min) / (spec.max - spec.min)) * (R - L);
  let s = T(L, 16, spec.label ? `${spec.label}: ${fmt(spec.value, unit)}` : fmt(spec.value, unit), "gm-big", "start", 15);
  s += `<rect x="${L}" y="${y}" width="${r1(R - L)}" height="12" rx="6" class="gm-track"/>`;
  if (spec.range) s += `<rect x="${r1(x(spec.range[0]))}" y="${y}" width="${r1(Math.max(2, x(spec.range[1]) - x(spec.range[0])))}" height="12" class="gm-band">`
    + title(`League range: ${fmt(spec.range[0], unit)} to ${fmt(spec.range[1], unit)}`) + "</rect>";
  s += `<rect x="${L}" y="${y + 3}" width="${r1(Math.max(2, x(spec.value) - L))}" height="6" rx="3" class="gm-f ${colour(spec.label, 0, slots)}">`
    + title(`${spec.label || "Value"}: ${fmt(spec.value, unit)}`) + "</rect>";
  spec.marks.forEach((m, i) => {
    const mx = x(m.value);
    s += `<line x1="${r1(mx)}" x2="${r1(mx)}" y1="${y - 3}" y2="${y + 15}" class="gm-mark ${colour(m.label, i + 1, slots)}">` + title(`${m.label}: ${fmt(m.value, unit)}`) + "</line>";
    const anchor = mx < L + 40 ? "start" : mx > R - 40 ? "end" : "middle";
    s += T(mx, y + 28 + (i % 2) * 12, `${fit(m.label, 70, 10)} ${fmt(m.value, unit)}`, "gm-p", anchor, 10);
  });
  s += T(L, y + 56 + (spec.marks.length > 1 ? 0 : -12), fmt(spec.min, unit), "gm-k", "start", 10) + T(R, y + 56 + (spec.marks.length > 1 ? 0 : -12), fmt(spec.max, unit), "gm-k", "end", 10);
  return { body: s, h: y + 60 + (spec.marks.length > 1 ? 0 : -12) };
}

export function svg(spec, width = 340, slots = null) {
  const W = Math.max(260, Math.min(640, Math.round(Number(width) || 340)));
  const draw = { bar: hbar, grouped: (s, w, sl) => hgroup(s, w, sl, false), stacked: (s, w, sl) => hgroup(s, w, sl, true),
    line, range, scatter, dumbbell, heat, meter }[spec.kind];
  const { body, h } = draw(spec, W, slots);
  const name = spec.title || "Chart";
  return `<svg xmlns="http://www.w3.org/2000/svg" class="gm-svg" viewBox="0 0 ${W} ${Math.ceil(h)}" role="img" aria-label="${esc(name)}">`
    + `<title>${esc(name)}</title>${body}</svg>`;
}

// Every value as text, for the small table under the chart (a phone can't hover a <title>).
export function tableOf(spec) {
  const t = tableRows(spec);
  if (spec.ref && ["bar", "grouped", "line"].includes(spec.kind)) {
    t.foot = [[String(spec.ref.label || "").trim() || "Reference line", fmt(spec.ref.value, spec.unit)]];
  }
  return t;
}

function tableRows(spec) {
  const u = spec.unit;
  switch (spec.kind) {
    case "bar": case "grouped": case "stacked": case "line":
      return { head: ["", ...spec.series.map((s) => s.name), ...(spec.band ? [spec.band.label || "range"] : [])],
        rows: spec.labels.map((l, i) => [l, ...spec.series.map((s) => fmt(s.values[i], u)),
          ...(spec.band ? [`${fmt(spec.band.low[i], u)} – ${fmt(spec.band.high[i], u)}`] : [])]) };
    case "range": return { head: ["", "Low", "Expected", "High"], rows: spec.labels.map((l, i) => [l, fmt(spec.low[i], u), fmt(spec.mid[i], u), fmt(spec.high[i], u)]) };
    case "dumbbell": return { head: ["", spec.from_label, spec.to_label], rows: spec.labels.map((l, i) => [l, fmt(spec.from[i], u), fmt(spec.to[i], u)]) };
    case "scatter": return { head: ["", spec.x_label || "x", spec.y_label || "y"], rows: spec.points.map((p) => [p.label, fmt(p.x), fmt(p.y)]) };
    case "heat": return { head: ["", ...spec.cols.map((c, j) => (spec.marked.includes(j) ? `${c} (${spec.mark_label})` : c))],
      rows: spec.rows.map((r, i) => [r, ...spec.cells[i].map(String)]) };
    case "meter": return { head: ["", "Value"], rows: [[spec.label || "Value", fmt(spec.value, u)],
      ...(spec.range ? [["League range", `${fmt(spec.range[0], u)} – ${fmt(spec.range[1], u)}`]] : []),
      ...spec.marks.map((m) => [m.label, fmt(m.value, u)])] };
  }
  return { head: [], rows: [] };
}
