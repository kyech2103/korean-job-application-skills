// krform.test.mjs — zero-dependency mock-DOM unit tests for krform.mjs fixes.
// Run: node scripts/krform.test.mjs
import assert from "node:assert/strict";
import * as kr from "../skills/korean-resume-autofill/scripts/krform.mjs";

// ---- Minimal DOM mock (supports querySelector/All, compareDocumentPosition, TreeWalker, CSS, window.$) ----
const DOCUMENT_POSITION_FOLLOWING = 4;
const DOCUMENT_POSITION_PRECEDING = 2;

function parseSimple(sel) {
  sel = sel.trim();
  let tag = null, id = null, cls = [], attrs = [];
  const rest = sel.replace(/\[([^\]]+)\]/g, (_, body) => {
    const m = /^([\w-]+)(?:([*^$]?=)(?:"([^"]*)"|'([^']*)'|([^\]]*)))?$/.exec(body.trim());
    if (m) attrs.push({ k: m[1], op: m[2] || "", v: m[3] ?? m[4] ?? m[5] ?? "" });
    return "";
  });
  rest.replace(/#([^\s.#:]+)/g, (_, x) => { id = x; return ""; })
    .replace(/\.([^\s.#:]+)/g, (_, x) => { cls.push(x); return ""; })
    .replace(/^([a-zA-Z0-9_-]+|\*)/, (_, x) => { if (x !== "*") tag = x.toUpperCase(); return ""; });
  return { tag, id, cls, attrs };
}

function matchSimple(el, spec) {
  if (!el || el.nodeType !== 1) return false;
  if (spec.tag && el.tagName !== spec.tag) return false;
  if (spec.id !== null && el.id !== spec.id) return false;
  for (const c of spec.cls) if (!el.classList.contains(c)) return false;
  for (const a of spec.attrs) {
    const has = el.hasAttribute(a.k);
    if (!a.op) { if (!has) return false; continue; }
    const val = (el.getAttribute(a.k) ?? "").replace(/\\(.)/g, "$1");
    const want = a.v.replace(/\\(.)/g, "$1");
    if (a.op === "=" && val !== want) return false;
    if (a.op === "^=" && !val.startsWith(want)) return false;
    if (a.op === "$=" && !val.endsWith(want)) return false;
    if (a.op === "*=" && !val.includes(want)) return false;
  }
  return true;
}

function splitSelectors(sel) {
  const parts = []; let cur = "", q = "", br = 0;
  for (const ch of sel) {
    if (q) { cur += ch; if (ch === q) q = ""; continue; }
    if (ch === '"' || ch === "'") { q = ch; cur += ch; continue; }
    if (ch === "[") br++;
    else if (ch === "]") br--;
    if (ch === "," && br === 0) { parts.push(cur.trim()); cur = ""; continue; }
    cur += ch;
  }
  if (cur.trim()) parts.push(cur.trim());
  return parts;
}

function matchSelector(el, sel) {
  for (const oneSel of splitSelectors(sel)) {
    const tokens = [];
    let cur = "", q = "", br = 0;
    for (const ch of oneSel.trim()) {
      if (q) { cur += ch; if (ch === q) q = ""; continue; }
      if (ch === '"' || ch === "'") { q = ch; cur += ch; continue; }
      if (ch === "[") br++;
      else if (ch === "]") br--;
      if (/\s/.test(ch) && br === 0) { if (cur) tokens.push(cur); cur = ""; continue; }
      cur += ch;
    }
    if (cur) tokens.push(cur);
    let idx = tokens.length - 1;
    if (idx < 0 || !matchSimple(el, parseSimple(tokens[idx--]))) continue;
    let p = el.parentElement;
    while (idx >= 0 && p) {
      if (matchSimple(p, parseSimple(tokens[idx]))) idx--;
      p = p.parentElement;
    }
    if (idx < 0) return true;
  }
  return false;
}

function createDoc() {
  const allNodes = (root) => {
    const res = [];
    const walk = (n) => { for (const c of n.childNodes || []) { res.push(c); walk(c); } };
    walk(root);
    return res;
  };
  const makeText = (data) => ({
    nodeType: 3, data, parentElement: null,
    get textContent() { return this.data; },
    compareDocumentPosition(other) {
      const list = allNodes(doc.body);
      const a = list.indexOf(this), b = list.indexOf(other);
      if (a < 0 || b < 0 || a === b) return 0;
      return a < b ? DOCUMENT_POSITION_FOLLOWING : DOCUMENT_POSITION_PRECEDING;
    },
  });
  const makeEl = (tag, attrs = {}, children = []) => {
    const attrMap = new Map(Object.entries(attrs).map(([k, v]) => [k, String(v)]));
    const dataset = {};
    for (const [k, v] of attrMap) {
      if (k.startsWith("data-")) {
        const camel = k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
        dataset[camel] = v;
      }
    }
    const datasetProxy = new Proxy(dataset, {
      set(target, prop, val) {
        target[prop] = String(val);
        const attr = "data-" + String(prop).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
        attrMap.set(attr, String(val));
        return true;
      },
      deleteProperty(target, prop) {
        delete target[prop];
        const attr = "data-" + String(prop).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
        attrMap.delete(attr);
        return true;
      },
    });
    const el = {
      nodeType: 1,
      tagName: tag.toUpperCase(),
      parentElement: null,
      childNodes: [],
      dataset: datasetProxy,
      value: attrs.value ?? "",
      checked: !!attrs.checked,
      disabled: attrs.disabled !== undefined && attrs.disabled !== false,
      readOnly: attrs.readonly !== undefined && attrs.readonly !== false,
      required: attrs.required !== undefined && attrs.required !== false,
      maxLength: attrs.maxlength !== undefined ? +attrs.maxlength : -1,
      placeholder: attrs.placeholder ?? "",
      type: (attrs.type ?? (tag.toLowerCase() === "textarea" ? "textarea" : tag.toLowerCase() === "select" ? "select-one" : "text")),
      options: [],
      selectedIndex: 0,
      isContentEditable: attrs.contenteditable === "true",
      _w: attrs._w ?? 200,
      _h: attrs._h ?? 30,
      _style: { display: attrs._display ?? "block", visibility: attrs._visibility ?? "visible", opacity: attrs._opacity ?? "1" },
      _listeners: {},
      shadowRoot: null,
      get id() { return attrMap.get("id") || ""; },
      set id(v) { attrMap.set("id", String(v)); },
      get name() { return attrMap.get("name") || ""; },
      set name(v) { attrMap.set("name", String(v)); },
      get className() { return attrMap.get("class") || ""; },
      set className(v) { attrMap.set("class", String(v)); },
      classList: { contains: (c) => (attrMap.get("class") || "").split(/\s+/).includes(c) },
      get offsetWidth() { return this._style.display === "none" || this._style.visibility === "hidden" ? 0 : this._w; },
      get offsetHeight() { return this._style.display === "none" || this._style.visibility === "hidden" ? 0 : this._h; },
      getClientRects() { return this._style.display === "none" ? [] : [{ width: this._w, height: this._h }]; },
      getBoundingClientRect() { return { left: 10, top: 10, width: this.offsetWidth, height: this.offsetHeight }; },
      getAttribute(k) { return attrMap.has(k) ? attrMap.get(k) : null; },
      setAttribute(k, v) {
        attrMap.set(k, String(v));
        if (k === "value") el.value = String(v);
        if (k === "aria-checked") { /* attr updated */ }
        if (k.startsWith("data-")) dataset[k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(v);
      },
      removeAttribute(k) {
        attrMap.delete(k);
        if (k.startsWith("data-")) delete dataset[k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())];
      },
      hasAttribute(k) { return attrMap.has(k); },
      appendChild(c) {
        if (typeof c === "string") c = makeText(c);
        c.parentElement = el;
        el.childNodes.push(c);
        if (el.tagName === "SELECT" && c.tagName === "OPTION") el.options.push(c);
        return c;
      },
      get children() { return el.childNodes.filter((c) => c.nodeType === 1); },
      get textContent() { return el.childNodes.map((c) => c.textContent).join(""); },
      set textContent(v) { el.childNodes = []; if (v) el.appendChild(makeText(String(v))); },
      get text() { return el.textContent; },
      get innerText() { return el.childNodes.map((c) => c.nodeType === 3 ? c.data : c.innerText).join(el.tagName === "DIV" ? "\n" : " "); },
      contains(other) {
        if (other === el) return true;
        return allNodes(el).includes(other);
      },
      closest(sel) {
        let p = el;
        while (p && p.nodeType === 1) { if (matchSelector(p, sel)) return p; p = p.parentElement; }
        return null;
      },
      querySelectorAll(sel) { return allNodes(el).filter((n) => n.nodeType === 1 && matchSelector(n, sel)); },
      querySelector(sel) { return el.querySelectorAll(sel)[0] || null; },
      scrollIntoView() {},
      addEventListener(ev, fn) { (el._listeners[ev] ||= []).push(fn); },
      dispatchEvent(ev) {
        for (const fn of el._listeners[ev.type] || []) fn(ev);
      },
      click() {
        el.dispatchEvent({ type: "click", target: el });
        if (el.tagName === "LABEL" && el.getAttribute("for")) {
          const t = doc.getElementById(el.getAttribute("for"));
          if (t && !t.checked) { t.checked = true; t.dispatchEvent({ type: "change" }); }
        }
      },
      focus() { doc.activeElement = el; el.dispatchEvent({ type: "focus" }); },
      blur() { if (doc.activeElement === el) doc.activeElement = null; el.dispatchEvent({ type: "blur" }); },
      compareDocumentPosition(other) {
        const list = allNodes(doc.body);
        const a = list.indexOf(el), b = list.indexOf(other);
        if (a < 0 || b < 0 || a === b) return 0;
        return a < b ? DOCUMENT_POSITION_FOLLOWING : DOCUMENT_POSITION_PRECEDING;
      },
    };
    if (tag.toLowerCase() === "input" && el.type === "text") el.labels = [];
    for (const c of children) el.appendChild(c);
    if (el.tagName === "SELECT") {
      const idx = el.options.findIndex((o) => o.hasAttribute("selected"));
      el.selectedIndex = idx >= 0 ? idx : 0;
      if (attrs.value === undefined) el.value = el.options[el.selectedIndex]?.value ?? "";
    }
    return el;
  };
  const body = makeEl("body");
  const documentElement = makeEl("html", {}, [body]);
  const doc = {
    body,
    documentElement,
    activeElement: null,
    title: "Test Page",
    querySelectorAll: (sel) => body.querySelectorAll(sel),
    querySelector: (sel) => body.querySelector(sel),
    getElementById: (id) => allNodes(body).find((n) => n.nodeType === 1 && n.id === id) || null,
    createTreeWalker(root) {
      const list = allNodes(root).filter((n) => n.nodeType === 3);
      let i = -1;
      return { nextNode: () => (++i < list.length ? list[i] : null) };
    },
  };
  return { doc, h: makeEl, t: makeText };
}

function makeEnv(doc, extraWin = {}) {
  const prev = {
    document: globalThis.document,
    window: globalThis.window,
    location: globalThis.location,
    NodeFilter: globalThis.NodeFilter,
    Event: globalThis.Event,
    getComputedStyle: globalThis.getComputedStyle,
  };
  const win = { ...extraWin };
  globalThis.document = doc;
  globalThis.window = win;
  globalThis.location = { href: "https://example.test/apply", pathname: "/apply" };
  globalThis.NodeFilter = { SHOW_TEXT: 4 };
  globalThis.Event = class Event { constructor(type, opts) { this.type = type; this.bubbles = !!opts?.bubbles; } };
  globalThis.getComputedStyle = (el) => el._style || { display: "block", visibility: "visible", opacity: "1" };

  let lastFocus = null;
  const page = {
    evaluate: async (fn, arg) => fn(arg),
    waitForTimeout: async (ms = 0) => new Promise((r) => setTimeout(r, Math.min(ms, 25))),
    waitForLoadState: async () => {},
    click: async (sel) => {
      const el = doc.querySelector(sel);
      if (!el) throw new Error("click missing " + sel);
      el.focus(); lastFocus = el; el.click();
    },
    fill: async (sel, val) => {
      const el = doc.querySelector(sel);
      if (!el) throw new Error("fill missing " + sel);
      el.focus(); lastFocus = el;
      el.value = String(val);
      el.dispatchEvent({ type: "input" });
    },
    press: async (sel, key) => {
      const el = doc.querySelector(sel);
      if (el) { el.focus(); lastFocus = el; el.dispatchEvent({ type: "keydown", key }); }
    },
    selectOption: async (sel, val) => {
      const el = doc.querySelector(sel);
      if (!el) throw new Error("selectOption missing " + sel);
      if (el._style?.display === "none") throw new Error("element hidden");
      el.value = val;
      el.selectedIndex = Math.max(0, el.options.findIndex((o) => o.value === val));
    },
    mouse: {
      click: async (_x, _y) => {
        if (lastFocus?.shadowRoot?.querySelector("input")) return;
      },
    },
    keyboard: {
      press: async (key) => {
        if (key === "Escape") win._onEsc?.();
        if (key === "Tab" && lastFocus) lastFocus.blur();
      },
      type: async (txt) => { if (win._onType) win._onType(txt); },
      insertText: async (txt) => { if (win._onType) win._onType(txt); },
      paste: async (txt) => { if (lastFocus) lastFocus.value = txt; },
    },
  };
  const restore = () => {
    for (const [k, v] of Object.entries(prev)) {
      if (v === undefined) delete globalThis[k]; else globalThis[k] = v;
    }
  };
  return { page, win, restore };
}

async function withEnv(doc, extraWin, fn) {
  const env = makeEnv(doc, extraWin);
  try { await fn(env); } finally { env.restore(); }
}

// 1. SEL tests
assert.equal(kr.SEL("k31"), '[data-kr-id="k31"]');
assert.equal(kr.SEL("652:_txtArea"), '[id="652:_txtArea"]');
assert.equal(kr.SEL("526:"), '[id="526:"]');
assert.equal(kr.SEL("#451:_txtFld"), '[id="451:_txtFld"]');
assert.equal(kr.SEL("workHistory.workExperiences.0.companyName"), '[name="workHistory.workExperiences.0.companyName"],[id="workHistory.workExperiences.0.companyName"]');
assert.equal(kr.SEL("career[0].company"), '[name="career[0].company"],[id="career[0].company"]');
assert.equal(kr.SEL("input:focus"), "input:focus");
assert.equal(kr.SEL('input[type="search"][data-type="college"]'), 'input[type="search"][data-type="college"]');

// 2. fmtDate tests
assert.equal(kr.fmtDate(null, { ph: "YYYY/MM/DD" }), "");
assert.equal(kr.fmtDate("", { ph: "YYYY/MM/DD" }), "");
assert.equal(kr.fmtDate({ ymd: "2020.01.28", ym: "2020.01" }, { ph: "YYYY/MM/DD" }), "2020/01/28");
assert.equal(kr.fmtDate({ ymd: null, ym: "2020.01" }, { ph: "YYYY/MM/DD" }), null);
assert.equal(kr.fmtDate({ ymd: "2025.09.01", ym: "2025.09" }, { ph: "YYYY-MM" }), "2025-09");
assert.equal(kr.fmtDate({ ymd: "2000.03.21", ym: "2000.03" }, { ph: "1990.01.01" }), "2000.03.21");
assert.equal(kr.fmtDate({ ymd: "2025.11.17", ym: "2025.11" }, { ph: "2026. 12" }), "2025.11");
assert.equal(kr.fmtDate({ ymd: "2025.11.17", ym: "2025.11" }, { dateKind: "YM", ph: "" }), "2025.11");
assert.equal(kr.fmtDate({ ymd: "2016.03.02", ym: "2016.03" }, { max: 8, ph: "" }), "20160302");

// 3. doSelect: safe 2-pass exact/negation guard + Selectric + ARIA combobox + SAP SF *_input
{
  const { doc, h } = createDoc();
  const selDeg = h("select", { name: "deg" }, [
    h("option", { value: "" }, ["선택"]),
    h("option", { value: "assoc" }, ["전문학사"]),
    h("option", { value: "bs" }, ["대학교(학사)"]),
  ]);
  const selTgt = h("select", { name: "tgt" }, [
    h("option", { value: "" }, ["선택"]),
    h("option", { value: "no" }, ["비대상"]),
    h("option", { value: "yes" }, ["대상자"]),
  ]);
  const selMil = h("select", { name: "prsMilitarySvcCategory", _display: "none" }, [
    h("option", { value: "" }, ["선택"]),
    h("option", { value: "304001" }, ["육군"]),
  ]);
  let selectricRefreshed = false;
  const jq = (el) => ({
    data: (k) => (k === "selectric" && el === selMil ? {} : null),
    selectric: (cmd) => { if (cmd === "refresh") selectricRefreshed = true; },
  });
  jq.fn = { selectric: () => {} };

  const combo = h("button", { role: "combobox", id: "grCombo" }, ["선택"]);
  const optList = h("div", { role: "listbox", _display: "none" }, [
    h("div", { role: "option" }, ["전문학사"]),
    h("div", { role: "option" }, ["학사"]),
  ]);
  combo.addEventListener("click", () => { optList._style.display = "block"; });
  optList.children[0].addEventListener("click", () => { combo.textContent = "전문학사"; optList._style.display = "none"; });
  optList.children[1].addEventListener("click", () => { combo.textContent = "학사"; optList._style.display = "none"; });

  const sfInp = h("input", { id: "526:_input", role: "combobox", "aria-controls": "526:_list", value: "" });
  const sfBtn = h("button", { id: "526:_selectButton" }, ["▼"]);
  const sfList = h("ul", { id: "526:_list", class: "sf-list-select", _display: "none" }, [
    h("li", { role: "option" }, ["전문학사"]),
    h("li", { role: "option" }, ["대학교(학사)"]),
  ]);
  sfBtn.addEventListener("click", () => { sfList._style.display = "block"; });
  sfList.children[1].addEventListener("click", () => { sfInp.value = "대학교(학사)"; sfList._style.display = "none"; });

  doc.body.appendChild(selDeg);
  doc.body.appendChild(selTgt);
  doc.body.appendChild(selMil);
  doc.body.appendChild(combo);
  doc.body.appendChild(optList);
  doc.body.appendChild(sfInp);
  doc.body.appendChild(sfBtn);
  doc.body.appendChild(sfList);

  await withEnv(doc, { $: jq }, async ({ page }) => {
    const r = await kr.fill(page, [
      { t: "select", f: "deg", v: "학사" },
      { t: "select", f: "tgt", v: "대상" },
      { t: "select", f: "prsMilitarySvcCategory", v: "육군" },
      { t: "select", f: "grCombo", v: "학사" },
      { t: "select", f: "526:_input", v: "학사" },
    ]);
    assert.equal(r[0].r, "OK"); assert.equal(selDeg.value, "bs");
    assert.equal(r[1].r, "OK"); assert.equal(selTgt.value, "yes");
    assert.equal(r[2].r, "OK"); assert.equal(selMil.value, "304001"); assert.equal(selectricRefreshed, true);
    assert.equal(r[3].r, "OK"); assert.equal(combo.textContent, "학사");
    assert.equal(r[4].r, "OK"); assert.equal(sfInp.value, "대학교(학사)");
  });
}

// 4. doRadio: Greeting async aria-checked + SAP SF <a role="radio"> with label[for]
{
  const { doc, h } = createDoc();
  const rg = h("div", { id: "degGroup", role: "radiogroup" });
  const rAssoc = h("button", { role: "radio", "aria-checked": "false" }, ["전문학사"]);
  const rBs = h("button", { role: "radio", "aria-checked": "false" }, ["학사"]);
  rAssoc.addEventListener("click", () => { rAssoc.setAttribute("aria-checked", "true"); });
  rBs.addEventListener("click", () => { setTimeout(() => rBs.setAttribute("aria-checked", "true"), 10); });
  rg.appendChild(rAssoc); rg.appendChild(rBs);

  const sfRg = h("div", { id: "660:", role: "radiogroup" });
  const sfY = h("a", { id: "661:_anchor", role: "radio", "aria-checked": "false" });
  const sfN = h("a", { id: "662:_anchor", role: "radio", "aria-checked": "false" });
  const sfYL = h("label", { for: "661:_anchor" }, ["예"]);
  const sfNL = h("label", { for: "662:_anchor" }, ["아니오"]);
  sfY.addEventListener("click", () => sfY.setAttribute("aria-checked", "true"));
  sfRg.appendChild(sfY); sfRg.appendChild(sfYL); sfRg.appendChild(sfN); sfRg.appendChild(sfNL);

  doc.body.appendChild(rg);
  doc.body.appendChild(sfRg);
  await withEnv(doc, {}, async ({ page }) => {
    const r1 = await kr.fill(page, [{ t: "radio", f: "#degGroup", v: "학사" }]);
    assert.equal(r1[0].r, "OK");
    assert.equal(rAssoc.getAttribute("aria-checked"), "false");
    assert.equal(rBs.getAttribute("aria-checked"), "true");
    const r2 = await kr.fill(page, [{ t: "radio", f: "#degGroup", v: "학사" }]);
    assert.equal(r2[0].r, "OK already");
    const r3 = await kr.fill(page, [{ t: "radio", f: "#degGroup", v: "전문학사" }]);
    assert.match(r3[0].r, /^KEEP/);
    const r4 = await kr.fill(page, [{ t: "radio", f: "660:", v: "예" }]);
    assert.equal(r4[0].r, "OK");
    assert.equal(sfY.getAttribute("aria-checked"), "true");
  });
}

// 5. doText: null date SKIP, data-maxlength, Greeting 0/300 counter, single-line guard, ui5date, zagdate
{
  const { doc, h } = createDoc();
  const dt = h("input", { name: "endDate", placeholder: "YYYY/MM/DD" });
  const skTa = h("textarea", { name: "carDescription", "data-maxlength": "500" });
  const grWrap = h("div", {}, [
    h("textarea", { name: "duties" }),
    h("span", {}, ["0/300"]),
  ]);
  const narrow = h("input", { name: "VFLD12", type: "text", _w: 210 });
  const ui5Inner = h("input", { type: "text", value: "" });
  const ui5 = h("ui5-date-picker-xweb-calendar-widget", { "ui5-date-picker": "", "format-pattern": "yyyy/MM/dd", required: "" });
  ui5.shadowRoot = { querySelector: (s) => (s === "input" ? ui5Inner : null) };
  const ui5Wrap = h("div", { id: "2170:_datepicker" }, [ui5]);

  const zagBtn = h("button", { name: "workStart", "data-scope": "date-picker", "data-part": "trigger" }, ["입사일"]);
  const zagPop = h("div", { "data-scope": "date-picker", "data-part": "content", "data-state": "closed", _display: "none" }, [
    h("div", {}, ["2025년"]),
    h("input", { placeholder: "2026. 12", value: "" }),
    h("button", { "data-part": "table-cell-trigger" }, ["11월"]),
  ]);
  zagBtn.addEventListener("click", () => { zagPop.setAttribute("data-state", "open"); zagPop._style.display = "block"; });
  zagPop.querySelector("button").addEventListener("click", () => {
    zagBtn.textContent = "2025. 11";
    zagPop.setAttribute("data-state", "closed");
    zagPop._style.display = "none";
  });

  doc.body.appendChild(dt); doc.body.appendChild(skTa); doc.body.appendChild(grWrap);
  doc.body.appendChild(narrow); doc.body.appendChild(ui5Wrap); doc.body.appendChild(zagBtn); doc.body.appendChild(zagPop);

  await withEnv(doc, { _onType: (txt) => { ui5.value = txt; ui5Inner.value = txt; } }, async ({ page }) => {
    const long550 = "a".repeat(505);
    const long320 = "b".repeat(320);
    const multiLong = "라인1\n" + "x".repeat(140);
    const r = await kr.fill(page, [
      { t: "text", f: "endDate", v: null, date: true },
      { t: "text", f: "carDescription", v: long550 },
      { t: "text", f: "duties", v: long320 },
      { t: "text", f: "VFLD12", v: multiLong },
      { t: "text", f: "VFLD12", v: multiLong, forceLong: true },
      { t: "text", f: "2170:_datepicker", v: { ymd: "2020.01.28", ym: "2020.01" }, date: true },
      { t: "text", f: "workStart", v: { ymd: "2025.11.17", ym: "2025.11" }, date: true },
    ]);
    assert.equal(r[0].r, "SKIP no value");
    assert.match(r[1].r, /^ASK 길이 초과 505\/500/);
    assert.match(r[2].r, /^ASK 길이 초과 320\/300/);
    assert.match(r[3].r, /^ASK 단일행/);
    assert.match(r[4].r, /^OK \(단일행 칸/);
    assert.equal(r[5].r, "OK"); assert.equal(ui5.value, "2020/01/28");
    assert.equal(r[6].r, "OK"); assert.equal(zagBtn.textContent, "2025. 11");
  });
}

// 6. doSearch: exact, leaf-child, direct:true, blur reset detection
{
  const { doc, h } = createDoc();
  const s1 = h("input", { name: "uni", type: "text" });
  const l1 = h("ul", { class: "ui-autocomplete", _display: "none" }, [
    h("li", {}, ["예시대학교 보건대학원"]),
    h("li", {}, ["예시대학교"]),
  ]);
  s1.addEventListener("input", () => { l1._style.display = "block"; });
  l1.children[1].addEventListener("click", () => { s1.value = "예시대학교"; l1._style.display = "none"; });

  const s2 = h("input", { name: "hs", type: "text" });
  const l2 = h("div", { role: "listbox", _display: "none" }, [
    h("div", { role: "option" }, [h("span", {}, ["예시고등학교"]), h("span", {}, ["전남"])]),
    h("div", { role: "option" }, [h("span", {}, ["예시고등학교"]), h("span", {}, ["예시시"])]),
  ]);
  s2.addEventListener("input", () => { l2._style.display = "block"; });
  l2.children[1].addEventListener("click", () => { s2.value = "예시고등학교"; l2._style.display = "none"; });

  const s3 = h("input", { name: "org", type: "text" });
  const l3 = h("ul", { class: "ui-autocomplete", _display: "none" }, [
    h("li", {}, ["검색결과가 없습니다.", h("button", {}, ["EXAMPLE LAB 직접 입력하기"])]),
  ]);
  s3.addEventListener("input", () => { l3._style.display = "block"; });
  l3.querySelector("button").addEventListener("click", () => { s3.value = "EXAMPLE LAB"; l3._style.display = "none"; });

  const s4 = h("input", { name: "flaky", type: "text" });
  const l4 = h("div", { role: "listbox", _display: "none" }, [
    h("div", { role: "option" }, ["예시제약"]),
  ]);
  s4.addEventListener("input", () => { l4._style.display = "block"; });
  l4.children[0].addEventListener("click", () => { s4.value = "예시제약"; l4._style.display = "none"; });
  s4.addEventListener("blur", () => { s4.value = ""; });

  doc.body.appendChild(s1); doc.body.appendChild(l1);
  doc.body.appendChild(s2); doc.body.appendChild(l2);
  doc.body.appendChild(s3); doc.body.appendChild(l3);
  doc.body.appendChild(s4); doc.body.appendChild(l4);

  await withEnv(doc, {}, async ({ page }) => {
    const r = await kr.fill(page, [
      { t: "search", f: "uni", v: "예시대학교" },
      { t: "search", f: "hs", v: "예시고등학교", hint: "예시시" },
      { t: "search", f: "org", v: "EXAMPLE LAB", direct: true },
      { t: "search", f: "flaky", v: "예시제약" },
    ]);
    assert.equal(r[0].r, "OK"); assert.equal(s1.value, "예시대학교");
    assert.equal(r[1].r, "OK"); assert.equal(s2.value, "예시고등학교");
    assert.equal(r[2].r, "OK"); assert.equal(s3.value, "EXAMPLE LAB");
    assert.match(r[3].r, /blur 후 값 초기화됨/);
  });
}

// 7. doRow: Greeting 항목 추가, SAP SF  추가
{
  const { doc, h } = createDoc();
  const c0 = h("input", { name: "workHistory.workExperiences.0.companyName" });
  const addGr = h("button", {}, ["항목 추가"]);
  addGr.addEventListener("click", () => { doc.body.appendChild(h("input", { name: "workHistory.workExperiences.1.companyName" })); });
  const sfBase = h("input", { name: "sf.0.company" });
  const addSf = h("span", { id: "641:_addRowBtn", role: "button" }, ["\ue1f6 추가"]);
  addSf.addEventListener("click", () => { doc.body.appendChild(h("input", { name: "sf.1.company" })); });
  doc.body.appendChild(c0); doc.body.appendChild(addGr); doc.body.appendChild(sfBase); doc.body.appendChild(addSf);
  await withEnv(doc, {}, async ({ page }) => {
    const r = await kr.fill(page, [
      { t: "row", base: "workHistory.workExperiences.0.companyName", next: "workHistory.workExperiences.1.companyName" },
      { t: "row", base: "sf.0.company", next: "sf.1.company" },
    ]);
    assert.equal(r[0].r, "OK");
    assert.equal(r[1].r, "OK");
  });
}

// 8. press: blocks SUBMIT_RE, SK whitespace + delayed opacity:0 popup, SAP SF span[role=button], Greeting disabled-after-save
{
  const { doc, h } = createDoc();
  const saveSk = h("button", { class: "btnTempSave" }, ["임시 저장"]);
  const pop = h("div", { id: "temporarySavePopup", _opacity: "0" }, [
    h("span", {}, ["작성중이던 지원서가 임시저장되었습니다."]),
    h("button", {}, ["확인"]),
  ]);
  pop.querySelector("button").addEventListener("click", () => { pop._style.opacity = "0"; pop._style.display = "none"; });
  saveSk.addEventListener("click", () => { setTimeout(() => { pop._style.opacity = "1"; pop._style.display = "block"; }, 20); });
  doc.body.appendChild(saveSk); doc.body.appendChild(pop);

  await withEnv(doc, {}, async ({ page }) => {
    await assert.rejects(() => kr.press(page, "최종 제출"), /BLOCKED/);
    const r = await kr.press(page, "임시저장");
    assert.equal(r.ok, true);
    assert.match(r.msgs.join(" "), /임시저장되었습니다/);
  });

  // Greeting disabled-after-save + already-disabled
  const d2 = createDoc();
  const gBtn = d2.h("button", {}, ["임시저장"]);
  gBtn.addEventListener("click", () => { gBtn.disabled = true; });
  d2.doc.body.appendChild(gBtn);
  await withEnv(d2.doc, {}, async ({ page }) => {
    const r1 = await kr.press(page, "임시저장");
    assert.equal(r1.ok, true);
    const r2 = await kr.press(page, "임시저장");
    assert.equal(r2.ok, false);
    assert.equal(r2.disabled, true);
  });

  // SAP SF <span role="button">저장</span> + banner
  const d3 = createDoc();
  const sfSave = d3.h("span", { id: "762:_saveBtn", role: "button" }, ["저장"]);
  const banner = d3.h("div", { role: "status", _display: "none" }, ["지원서 초안이 저장되었습니다."]);
  sfSave.addEventListener("click", () => { banner._style.display = "block"; });
  d3.doc.body.appendChild(sfSave); d3.doc.body.appendChild(banner);
  await withEnv(d3.doc, {}, async ({ page }) => {
    const r = await kr.press(page, "저장");
    assert.equal(r.ok, true);
  });
}

// 9. prompts: SAP SF, SK Careers, Greeting HR
{
  // SAP SF: date "2026/12/25" above Q1 must NOT become max=12; Q2 must not duplicate
  const { doc, h } = createDoc();
  doc.body.appendChild(h("div", {}, ["최종 수정일: 2026/12/25"]));
  doc.body.appendChild(h("div", {}, [
    h("label", { for: "652:_txtArea" }, ["[Motivation Fit] 01. 지원 이유를 기재하여 주시기 바랍니다.(1,000자 이내)"]),
    h("textarea", { id: "652:_txtArea", maxlength: "1000" }),
  ]));
  doc.body.appendChild(h("div", {}, [
    h("div", {}, ["답변의 길이는 1000자 이내여야 합니다."]),
    h("div", {}, ["[Culture Fit] 02. 치열했던 경험을 들려 주세요.(1,000자 이내)"]),
    h("textarea", { id: "656:_txtArea", maxlength: "1000" }),
  ]));
  await withEnv(doc, {}, async ({ page }) => {
    const r = await kr.prompts(page, { company: "GC녹십자" });
    assert.equal(r.qs.length, 2);
    assert.equal(r.qs[0].max, 1000);
    assert.equal(r.qs[1].max, 1000);
    assert.equal(r.qs[1].q.includes("답변의 길이는"), false);
    assert.equal(r.qs[1].q.split("치열했던").length, 2);
  });

  // SK Careers: only sfiAnsDesc_* included, .appRequired + data-maxlength
  const s2 = createDoc();
  s2.doc.body.appendChild(s2.h("textarea", { name: "carDescription" }));
  s2.doc.body.appendChild(s2.h("textarea", { name: "expdocAnsDesc_27" }));
  s2.doc.body.appendChild(s2.h("div", {}, [
    s2.h("div", {}, ["1. 문제 해결 경험을 기술하십시오.(1,000자 10단락 이내) *"]),
    s2.h("textarea", { name: "sfiAnsDesc_28", class: "appRequired", "data-maxlength": "1000" }),
    s2.h("span", {}, ["0/1,000"]),
  ]));
  await withEnv(s2.doc, {}, async ({ page }) => {
    const r = await kr.prompts(page, { company: "SK바이오텍" });
    assert.equal(r.qs.length, 1);
    assert.equal(r.qs[0].field, "sfiAnsDesc_28");
    assert.equal(r.qs[0].req, true);
    assert.equal(r.qs[0].max, 1000);
  });

  // Greeting HR: only coverLetter.*, both 신입/경력 lines kept, unlimited:true
  const s3 = createDoc();
  s3.doc.body.appendChild(s3.h("textarea", { name: "workHistory.workExperiences.0.dutiesResponsibility" }));
  s3.doc.body.appendChild(s3.h("div", {}, [
    s3.h("div", {}, ["(신입·계약직) 1. 지원 동기를 기술해주세요."]),
    s3.h("div", {}, ["(경력) 1. 핵심 경험을 기술해주세요."]),
    s3.h("textarea", { name: "coverLetter.customAttributeAnswers.1", required: "" }),
  ]));
  await withEnv(s3.doc, {}, async ({ page }) => {
    const r = await kr.prompts(page, { company: "비티젠" });
    assert.equal(r.qs.length, 1);
    assert.equal(r.qs[0].unlimited, true);
    assert.match(r.qs[0].q, /신입·계약직/);
    assert.match(r.qs[0].q, /경력/);
  });
}

// 10. missing: skips coverLetter, catches .appRequired, ui5date, radiogroup, [data-error="true"]
{
  const { doc, h } = createDoc();
  doc.body.appendChild(h("textarea", { name: "coverLetter.1", required: "" }));
  doc.body.appendChild(h("input", { name: "skReq", class: "appRequired", value: "" }));
  doc.body.appendChild(h("ui5-date-picker-xweb-calendar-widget", { "ui5-date-picker": "", required: "", title: "복무기간", value: "" }));
  const rg = h("div", { id: "rgReq", role: "radiogroup", "aria-required": "true" }, [
    h("button", { role: "radio", "aria-checked": "false" }, ["학사"]),
  ]);
  doc.body.appendChild(rg);
  doc.body.appendChild(h("input", { name: "errField", "data-error": "true", value: "x" }));
  await withEnv(doc, {}, async ({ page }) => {
    const m = await kr.missing(page);
    assert.equal(m.some((x) => x.includes("coverLetter")), false);
    assert.ok(m.includes("skReq"));
    assert.ok(m.includes("복무기간"));
    assert.ok(m.includes("rgReq"));
    assert.ok(m.includes("errField(오류)"));
  });
}

// 11. scan: Selectric wrapper, labelled radiogroup, combobox, ui5date, zagdate, .appRequired, 0/300 counter; prompts ignores short generic aria-label
{
  const { doc, h } = createDoc();
  const selWrap = h("div", { class: "selectric-wrapper" }, [
    h("div", { class: "selectric-hide-select" }, [
      h("select", { name: "prsMilitarySvcCategory", _opacity: "0" }, [
        h("option", { value: "" }, ["선택"]),
        h("option", { value: "304001" }, ["육군"]),
      ]),
    ]),
  ]);
  const rg = h("div", { id: "degRg", role: "radiogroup", "aria-label": "학위구분" }, [
    h("button", { role: "radio", "aria-checked": "false" }, ["전문학사"]),
    h("button", { role: "radio", "aria-checked": "true" }, ["학사"]),
  ]);
  const cb = h("button", { role: "combobox", name: "locCombo", "aria-label": "학교소재지" }, ["선택"]);
  const ui5 = h("ui5-date-picker-xweb-calendar-widget", { "ui5-date-picker": "", required: "", title: "입대일", "format-pattern": "yyyy/MM/dd", value: "" });
  const zd = h("button", { name: "workStart", "data-scope": "date-picker", "data-part": "trigger", "aria-label": "입사일" }, ["입사일"]);
  const reqInp = h("input", { name: "skField", class: "appRequired" });
  const grWrap = h("div", {}, [
    h("textarea", { name: "duties" }),
    h("span", {}, ["0/300"]),
  ]);
  doc.body.appendChild(selWrap); doc.body.appendChild(rg); doc.body.appendChild(cb);
  doc.body.appendChild(ui5); doc.body.appendChild(zd); doc.body.appendChild(reqInp); doc.body.appendChild(grWrap);

  await withEnv(doc, {}, async ({ page }) => {
    const sc = await kr.scan(page, { print: false });
    assert.ok(sc.out.some((l) => l.includes("prsMilitarySvcCategory select")));
    assert.ok(sc.out.some((l) => l.includes('radiogroup "학위구분" {전문학사|●학사}')));
    assert.ok(sc.out.some((l) => l.includes("locCombo combobox")));
    assert.ok(sc.out.some((l) => l.includes("ui5date(*)")));
    assert.ok(sc.out.some((l) => l.includes("workStart datepicker")));
    assert.ok(sc.out.some((l) => l.includes("skField text(*)")));
    assert.ok(sc.out.some((l) => l.includes("duties textarea max300")));
  });

  const pDoc = createDoc();
  pDoc.doc.body.appendChild(pDoc.h("div", {}, [
    pDoc.h("div", {}, ["지원 직무를 선택한 구체적인 이유를 작성해 주세요.(1,000자 이내)"]),
    pDoc.h("textarea", { name: "coverLetter.1", "aria-label": "답변 입력", maxlength: "1000" }),
  ]));
  await withEnv(pDoc.doc, {}, async ({ page }) => {
    const r = await kr.prompts(page, { company: "테스트" });
    assert.equal(r.qs.length, 1);
    assert.match(r.qs[0].q, /지원 직무를 선택한 구체적인 이유/);
  });
}

// essays: finished answers go to the box that shows their question, line breaks intact, nothing overwritten unasked
{
  const fs = await import("node:fs/promises"), os = await import("node:os"), path = await import("node:path");
  const file = path.join(await fs.mkdtemp(path.join(os.tmpdir(), "kr-")), "x_essays.json");
  const Q = ["1. 지원 동기와 입사 후 포부를 적어 주세요.", "2. 협업으로 문제를 해결한 경험을 적어 주세요."];
  await fs.writeFile(file, JSON.stringify({ questions: [
    { q_num: 1, header: Q[0], paste: "[첫 제목]\n첫 문단입니다.\n\n둘째 문단입니다." },
    { q_num: 2, header: Q[1], paragraphs: ["[둘째 제목]\n본문입니다.", "마무리입니다."] }] }), "utf8");
  const build = (order, extra = {}) => {
    const { doc, h } = createDoc();
    for (const i of order) doc.body.appendChild(h("div", {}, [h("div", {}, [Q[i].slice(3)]), h("textarea", { name: `sfiAnsDesc_${i}`, maxlength: "1000", ...(extra[i] || {}) })]));
    const box = (i) => allBoxes(doc).find((e) => e.name === `sfiAnsDesc_${i}`);
    return { doc, box };
  };
  const allBoxes = (doc) => doc.querySelectorAll("textarea");
  // the page lists the questions in the other order
  const a = build([1, 0]);
  await withEnv(a.doc, {}, async ({ page }) => {
    const r = await kr.essays(page, { file });
    assert.equal(r.ok, true, JSON.stringify(r.out));
    assert.equal(a.box(0).value, "[첫 제목]\n첫 문단입니다.\n\n둘째 문단입니다.");
    assert.equal(a.box(1).value, "[둘째 제목]\n본문입니다.\n\n마무리입니다.");
    const again = await kr.essays(page, { file });
    assert.ok(again.ok && again.out.every((x) => x.same));
  });
  const b = build([0, 1], { 0: { value: "사용자가 쓰던 글" } });
  await withEnv(b.doc, {}, async ({ page }) => {
    const r = await kr.essays(page, { file, save: "임시저장" });
    assert.equal(r.ok, false); assert.equal(r.saved, undefined);
    assert.equal(b.box(0).value, "사용자가 쓰던 글");
    assert.equal((await kr.essays(page, { file, force: true })).ok, true);
  });
  const c = build([0, 1], { 1: { maxlength: "5" } });
  await withEnv(c.doc, {}, async ({ page }) => {
    const r = await kr.essays(page, { file });
    assert.equal(r.out[0].ok, true); assert.match(r.out[1].why, /5자까지/);
  });

  // formatted_text fallback, short header match, empty text guard, and date vs real counter
  const dFile = path.join(await fs.mkdtemp(path.join(os.tmpdir(), "kr-")), "fmt_essays.json");
  await fs.writeFile(dFile, JSON.stringify({ questions: [
    { q_num: 1, header: "1. 지원동기", formatted_text: "[제목]\n포맷된 본문입니다." },
    { q_num: 2, header: "2. 협업으로 문제를 해결한 경험을 적어 주세요.", formatted_text: "[둘째]\n협업 본문입니다." }] }), "utf8");
  const d = createDoc();
  d.doc.body.appendChild(d.h("div", {}, [d.h("div", {}, ["협업으로 문제를 해결한 경험을 적어 주세요."]), d.h("textarea", { name: "sfiAnsDesc_1", maxlength: "1000" })]));
  d.doc.body.appendChild(d.h("div", {}, [d.h("div", {}, ["지원동기 (2026/05/01 마감)"]), d.h("textarea", { name: "sfiAnsDesc_0", maxlength: "1000" })]));
  await withEnv(d.doc, {}, async ({ page }) => {
    const r = await kr.essays(page, { file: dFile });
    assert.equal(r.ok, true, JSON.stringify(r.out));
    assert.equal(allBoxes(d.doc).find((e) => e.name === "sfiAnsDesc_0").value, "[제목]\n포맷된 본문입니다.");
    assert.equal(allBoxes(d.doc).find((e) => e.name === "sfiAnsDesc_1").value, "[둘째]\n협업 본문입니다.");
  });
  const eFile = path.join(await fs.mkdtemp(path.join(os.tmpdir(), "kr-")), "empty_essays.json");
  await fs.writeFile(eFile, JSON.stringify({ questions: [{ q_num: 1, header: "1. 지원동기", paste: "" }] }), "utf8");
  const eDoc = createDoc();
  eDoc.doc.body.appendChild(eDoc.h("div", {}, [eDoc.h("div", {}, ["지원동기"]), eDoc.h("textarea", { name: "sfiAnsDesc_0", maxlength: "1000" })]));
  await withEnv(eDoc.doc, {}, async ({ page }) => {
    const r = await kr.essays(page, { file: eFile, save: "임시저장" });
    assert.equal(r.ok, false); assert.equal(r.saved, undefined);
    assert.match(r.out[0].why, /비어 있음/);
  });
  const fDoc = createDoc();
  fDoc.doc.body.appendChild(fDoc.h("div", {}, [fDoc.h("div", {}, ["지원동기"]), fDoc.h("textarea", { name: "sfiAnsDesc_0", maxlength: "2000" }), fDoc.h("span", {}, ["1200 / 1,000자"])]));
  await withEnv(fDoc.doc, {}, async ({ page }) => {
    const fFile = path.join(await fs.mkdtemp(path.join(os.tmpdir(), "kr-")), "over_essays.json");
    await fs.writeFile(fFile, JSON.stringify({ questions: [{ q_num: 1, header: "1. 지원동기", paste: "본문입니다." }] }), "utf8");
    const r2 = await kr.essays(page, { file: fFile });
    assert.equal(r2.ok, false); assert.match(r2.out[0].why, /글자 수 초과/);
  });
}

console.log("ALL_TESTS_PASS");
