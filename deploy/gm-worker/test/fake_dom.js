// A tiny fake DOM: just enough of the browser for the chat page's app.js (GP1's click-through test,
// test/gp1_page.test.js). Not a browser: no layout, no CSS, no real HTML parsing (render()'s output is
// kept as a string).
class ClassList {
  constructor(n) { this.n = n; }
  get list() { return (this.n._cls || "").split(/\s+/).filter(Boolean); }
  add(...c) { this.n._cls = [...new Set([...this.list, ...c])].join(" "); }
  remove(...c) { this.n._cls = this.list.filter((x) => !c.includes(x)).join(" "); }
  contains(c) { return this.list.includes(c); }
  toggle(c, on) { const has = this.contains(c); if (on === undefined) on = !has; if (on) this.add(c); else this.remove(c); return on; }
}
export class N {
  constructor(tag, doc) {
    this.tagName = String(tag).toUpperCase(); this.nodeName = this.tagName.toLowerCase(); this.children = [];
    this.parentElement = null; this.attrs = {}; this._text = ""; this._html = null; this._cls = ""; this.dataset = {};
    this.listeners = {}; this.hidden = false; this.style = {}; this.value = ""; this.disabled = false; this.doc = doc;
    this.classList = new ClassList(this); this.scrollTop = 0; this.scrollHeight = 100; this.clientHeight = 100; this.clientWidth = 360;
  }
  get className() { return this._cls; } set className(v) { this._cls = String(v); }
  get id() { return this.attrs.id || ""; } set id(v) { this.attrs.id = v; }
  get childNodes() { return [...this.children]; }
  get textContent() { return this._text + (this._html ? this._html.replace(/<[^>]*>/g, "") : "") + this.children.map((c) => c.textContent).join(""); }
  set textContent(v) { this.children.forEach((c) => (c.parentElement = null)); this.children = []; this._html = null; this._text = String(v ?? ""); }
  get innerHTML() { return this._html ?? ""; }
  set innerHTML(v) { this.children = []; this._text = ""; this._html = String(v); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "class") this._cls = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  _adopt(x) {
    if (typeof x === "string") { const t = new N("#text", this.doc); t._text = x; x = t; }
    if (x.tagName === "#FRAGMENT") return [...x.children].map((c) => { x.children = []; return this._adopt(c); }).flat();
    if (x.parentElement) x.remove();
    x.parentElement = this;
    return [x];
  }
  append(...xs) { for (const x of xs) this.children.push(...this._adopt(x)); }
  after(...xs) {
    const p = this.parentElement; const i = p.children.indexOf(this);
    const add = xs.flatMap((x) => p._adopt(x));
    p.children.splice(p.children.indexOf(this) + 1, 0, ...add);
  }
  remove() { const p = this.parentElement; if (p) { p.children = p.children.filter((c) => c !== this); this.parentElement = null; } }
  _all() { return this.children.flatMap((c) => [c, ...c._all()]); }
  _match(sel) {
    const m = /^([a-z0-9]*)((?:\.[\w-]+)*)$/i.exec(sel.trim());
    if (!m) throw new Error("selector " + sel);
    if (m[1] && this.nodeName !== m[1].toLowerCase()) return false;
    return m[2].split(".").filter(Boolean).every((c) => this.classList.contains(c));
  }
  querySelectorAll(sel) { return this._all().filter((n) => n.tagName !== "#TEXT" && n._match(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) { let n = this; while (n) { if (sel.startsWith("#") ? n.id === sel.slice(1) : n._match(sel)) return n; n = n.parentElement; } return null; }
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }
  dispatch(t, extra = {}) {
    const e = { type: t, target: this, preventDefault() {}, stopPropagation() {}, key: extra.key, shiftKey: false, isComposing: false, ...extra };
    for (const f of this.listeners[t] || []) f(e);
    if (t === "click") for (const f of this.doc.listeners.click || []) f(e);
    return e;
  }
  click() { if (!this.disabled) this.dispatch("click"); }
  focus() {}
  get colSpan() { return 1; } set colSpan(v) {}
}
export function makeDocument() {
  const doc = { listeners: {}, visibilityState: "visible", byId: new Map() };
  const root = new N("body", doc);
  doc.body = root;
  doc.createElement = (t) => new N(t, doc);
  doc.createTextNode = (t) => { const n = new N("#text", doc); n._text = String(t); return n; };
  doc.createDocumentFragment = () => new N("#fragment", doc);
  doc.importNode = (n) => n;
  doc.addEventListener = (t, f) => { (doc.listeners[t] ||= []).push(f); };
  doc.dispatch = (t) => { for (const f of doc.listeners[t] || []) f({ type: t, target: root }); };
  doc.getElementById = (id) => {
    if (!doc.byId.has(id)) { const n = new N(id === "msgs" ? "div" : "div", doc); n.id = id; root.append(n); doc.byId.set(id, n); }
    return doc.byId.get(id);
  };
  return doc;
}
export const texts = (n) => n.textContent;
