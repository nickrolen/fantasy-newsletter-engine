// The GM's answer, as safe HTML: the chat page's only way to show model text.
//
// Everything is escaped first; then a small, fixed set of Markdown the GM uses
// is turned into tags this file writes itself: **bold**, *italic*, `code`,
// "- " / "* " lists, "1. " lists, "#" headings (shown bold), "| a | b |"
// tables (12-02: the GM likes them; in a scrolling box on a phone),
// blank-line paragraphs and single line breaks. No links, images or raw HTML: whatever
// the model writes, nothing it says becomes markup of its own, and no tag
// ever carries an attribute but the heading's fixed class.
//
// GT1 (12-02): a fenced block whose info string is "chart" becomes a fixed, empty placeholder,
// <figure class="gmchart"></figure>, never anything the model wrote; the page (app.js) fills the n-th
// figure from the n-th block (chartBlocks), validated and drawn by charts.js.
//
// Review 12-02: a list stays open across blank lines (models space their
// items out), and a numbered list whose numbers aren't 1, 2, 3... keeps them
// as text, so "5." never shows as "1."; code spans are cut out before bold
// and italic, so the two can't interleave.

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function esc(text) {
  return String(text).replace(/[&<>"']/g, (c) => ESC[c]);
}

function emphasis(s) {
  return s
    .replace(/\*\*([^*\n]+?)\*\*/g, "<b>$1</b>")
    .replace(/(^|[\s(])\*([^*\s][^*\n]*?)\*(?=[\s).,;:!?]|$)/g, "$1<i>$2</i>");
}

function inline(s) {
  // s is already escaped: the patterns only add tags around escaped text.
  // Odd pieces of the split are code spans: left alone inside <code>.
  return s.split(/`([^`\n]+)`/).map((part, i) => (i % 2 ? `<code>${part}</code>` : emphasis(part))).join("");
}

const BULLET = /^\s*[-*•]\s+(.*)$/;
const ROW = /^\s*\|.*\|\s*$/;
const RULE_ROW = /^\s*\|(\s*:?-{2,}:?\s*\|)+\s*$/;

function cells(line) {
  return line.trim().slice(1, -1).split("|").map((c) => inline(c.trim()));
}

// rows: escaped "| ... |" lines. A rule row ("|---|") after the first makes
// the first a header; any other rule row is dropped.
function table(rows) {
  const head = rows.length > 1 && RULE_ROW.test(rows[1]) ? cells(rows[0]) : null;
  const body = rows.slice(head ? 2 : 0).filter((r) => !RULE_ROW.test(r)).map(cells);
  const width = Math.max(head ? head.length : 0, ...body.map((r) => r.length));
  const pad = (r) => r.concat(Array(width - r.length).fill(""));
  return '<div class="tbl"><table>'
    + (head ? `<tr>${pad(head).map((c) => `<th>${c}</th>`).join("")}</tr>` : "")
    + body.map((r) => `<tr>${pad(r).map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")
    + "</table></div>";
}
const NUMBER = /^\s*(\d{1,3})[.)]\s+(.*)$/;
const CHART_OPEN = /^\s*```\s*chart\b/i;
const FENCE = /^\s*```/;
const SLOT = "\u0001chart\u0001";        // a chart block's line while the text is rendered

// The answer's chart blocks, in order: {json, closed}. An unclosed block (still streaming, or cut off)
// runs to the end of the text.
export function chartBlocks(text) {
  const out = [];
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  for (let k = 0; k < lines.length; k++) {
    if (!CHART_OPEN.test(lines[k])) continue;
    const body = [];
    let closed = false;
    for (k++; k < lines.length; k++) {
      if (FENCE.test(lines[k])) { closed = true; break; }
      body.push(lines[k]);
    }
    out.push({ json: body.join("\n"), closed });
  }
  return out;
}

function withSlots(text) {
  const lines = String(text || "").replace(/[\u0000\u0001]/g, "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  for (let k = 0; k < lines.length; k++) {
    if (!CHART_OPEN.test(lines[k])) { out.push(lines[k]); continue; }
    for (k++; k < lines.length && !FENCE.test(lines[k]); k++);
    out.push("", SLOT, "");
  }
  return out.join("\n");
}

export function render(text) {
  const lines = esc(withSlots(text)).split("\n");
  const out = [];
  let para = [], list = null;
  const flushPara = () => {
    if (para.length) out.push(`<p>${para.map(inline).join("<br>")}</p>`);
    para = [];
  };
  const flushList = () => {
    if (!list) return;
    if (list.tag === "ul") out.push(`<ul>${list.items.map((i) => `<li>${inline(i.text)}</li>`).join("")}</ul>`);
    else if (list.items.every((it, k) => it.n === k + 1) || list.items.every((it) => it.n === 1)) {   // 1, 2, 3 or 1, 1, 1
      out.push(`<ol>${list.items.map((i) => `<li>${inline(i.text)}</li>`).join("")}</ol>`);
    } else {
      for (const it of list.items) out.push(`<p>${it.n}. ${inline(it.text)}</p>`);   // its own numbers, as text
    }
    list = null;
  };
  const kindOf = (line) => (BULLET.test(line) ? "ul" : NUMBER.test(line) ? "ol" : null);
  for (let k = 0; k < lines.length; k++) {
    const line = lines[k].trimEnd();
    if (line === SLOT) { flushPara(); flushList(); out.push('<figure class="gmchart"></figure>'); continue; }
    if (!line.trim()) {
      flushPara();
      // a blank line inside a list: keep it open when the next line is another item of the same kind
      let j = k + 1;
      while (j < lines.length && !lines[j].trim()) j++;
      if (list && j < lines.length && kindOf(lines[j]) === list.tag) { k = j - 1; continue; }
      flushList();
      continue;
    }
    if (ROW.test(line)) {
      flushPara(); flushList();
      const rows = [];
      while (k < lines.length && ROW.test(lines[k])) rows.push(lines[k++].trimEnd());
      k--;
      out.push(table(rows));
      continue;
    }
    const b = line.match(BULLET), n = line.match(NUMBER);
    if (b || n) {
      flushPara();
      const tag = b ? "ul" : "ol";
      if (!list || list.tag !== tag) { flushList(); list = { tag, items: [] }; }
      list.items.push(b ? { text: b[1] } : { n: Number(n[1]), text: n[2] });
      continue;
    }
    flushList();
    const head = line.match(/^\s*#{1,6}\s+(.*)$/);
    if (head) { flushPara(); out.push(`<p class="h">${inline(head[1])}</p>`); continue; }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { flushPara(); continue; }
    para.push(line);
  }
  flushPara(); flushList();
  return out.join("");
}
