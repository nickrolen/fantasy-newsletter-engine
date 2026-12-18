// DEC1 (12-18; Nick 12-17: "every single number presented on both the hub and the newsletter should have one
// decimal point. FP, percents, all of it, everywhere"): THE GM's ONE NUMBER FORMAT, for the page's cards and
// charts (public/) and the Worker's own strings (src/ imports it). It prints as the hub's modules/hub_v2/text.py
// does: one decimal, thousands separators, minus U+2212, "0.0" with no sign, and Python's rounding (half to even
// on an exact tie: 43.25 -> 43.2, as the hub prints it; JavaScript's toFixed would say 43.3). Counts (games,
// starts, adds, days, players), records, ranks, dates, American odds and money stay as they are.
export const MINUS = "\u2212";

// a count's unit on a chart: its values stay whole ("3 games"), every other unit gets one decimal
const COUNT_UNITS = /^(?:games?|starts?|adds?|days?|players?|weeks?|picks?|seasons?|trades?|pickups?|keepers?|wins?|titles?)$/i;
export const isCountUnit = (unit) => COUNT_UNITS.test(String(unit || "").trim());

// the tenths a number prints as (an integer), as Python's f"{round(x, 9):.1f}" does: the float drift of a sum
// taken off first, then the double's exact value rounded (toFixed does that), except an exact tie (a quarter:
// x * 4 an odd integer), which Python sends to even and toFixed sends up
export function tenths(v) {
  const x = Math.round(Number(v) * 1e9) / 1e9;
  const q = x * 4;                                 // exact: a power of two
  if (Number.isInteger(q) && Math.abs(q) % 2 === 1) {
    const t = x * 10;                              // exact for a quarter (k + 0.5)
    const f = Math.floor(t);
    return f % 2 === 0 ? f : f + 1;
  }
  return Math.round(Number(x.toFixed(1)) * 10);
}

function body(n) {                               // |tenths| -> "1,756.0"
  const a = Math.abs(n);
  return `${Math.floor(a / 10).toLocaleString("en-US")}.${a % 10}`;
}

// a measured number: "1,756.0", "−12.5", "0.0"
export function num1(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = tenths(v);
  return (n < 0 ? MINUS : "") + body(n);
}

// with its sign: "+51.0", "−181.5", "0.0"
export function signed1(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = tenths(v);
  return (n > 0 ? "+" : n < 0 ? MINUS : "") + body(n);
}

// a share or a chance given 0-100: "64.0%"; from a fraction 0-1: pctOf(0.64) "64.0%"
export const share1 = (v) => `${num1(v)}%`;
export const pctOf = (x) => share1(100 * Number(x));
export const signedPctOf = (x) => `${signed1(100 * Number(x))}%`;
