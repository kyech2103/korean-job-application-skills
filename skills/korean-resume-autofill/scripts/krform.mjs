// krform.mjs — reusable Korean ATS form engine for ego-browser rounds.
// Import from a round .mjs:  import * as kr from 'file:///<SKILLS>/korean-resume-autofill/scripts/krform.mjs'
// Guarantees: never clicks a final-submit control, never overwrites a value already on the page,
// one failing field never aborts the rest, every write is read back.

const fs = await import("node:fs/promises");
export const SUBMIT_RE = /최종\s*제출|제출\s*하기|지원서\s*제출|지원\s*완료|입사\s*지원\s*하기|^\s*제출\s*$|^\s*지원\s*하기\s*$/;
const SUBMIT_MSG_RE = /최종\s*제출|제출\s*(?:하시겠|후에?는?\s*수정|하면)|지원을?\s*완료/;
const ATS_RE = /recruiter\.co\.kr|jobda\.im|greetinghr\.com|ninehire|saramin|jobkorea|sapsf\.com|successfactors|careers?\d*\.|recruit|apply/i;
const TITLE_RE = /이력서|지원서|입사\s*지원|채용|자기소개서|공고|recruit|career|apply/i;
const one = (s) => String(s ?? "").replace(/\s+/g, " ").trim();

export const loadProfile = async (file) => JSON.parse(await fs.readFile(file, "utf8"));

/** Attach to the user's open application tab. match = RegExp/string on url+title; label = "p1" to force. */
export async function open({ match = ATS_RE, label, space } = {}) {
  const re = match instanceof RegExp ? match : new RegExp(match, "i");
  const all = await listTaskSpaces();
  const order = all.filter((s) => space === undefined || s.id === space || s.name === space);
  order.sort((a, b) => Number(!!b.active) - Number(!!a.active));
  const seen = [];
  for (const s of order) {
    if (s.ownership === "closed") continue;
    const titles = s.recentTabTitles ?? [];
    // claiming takes the space away from the user, so only claim one that looks like an application
    if (s.ownership !== "agent" && space === undefined && !titles.some((t) => TITLE_RE.test(t) || re.test(t))) { seen.push(...titles.map((t) => `(space ${s.id}) ${one(t).slice(0, 40)}`)); continue; }
    const id = s.id ?? s.name;
    const task = s.ownership === "user" ? await claimTaskSpace(id)
      : s.ownership === "agentDelegatedToUser" ? await takeOverTaskSpace(id) : await taskSpace(id);
    const tabs = await task.tabs();
    const hit = tabs.find((t) => (label ? t.label === label : re.test(`${t.url} ${t.title}`)));
    if (hit) {
      const page = hit.label ? task.page(hit.label) : await task.adopt(hit.page);
      console.log(`OPEN space=${id} ${page.label} "${one(hit.title).slice(0, 60)}" ${String(hit.url).split("?")[0]}`);
      return { task, page };
    }
    seen.push(...tabs.map((t) => `${t.label ?? "-"} ${one(t.title).slice(0, 40)}`));
  }
  throw new Error(`No application tab matches ${re}. Tabs: ${seen.join(" | ") || "none"} — 맞는 탭이 있으면 open({ space: <id>, match: <url 일부> })`);
}

/** Compact scan: one line per field (radio groups collapsed). Full detail goes to `file`, never to stdout. */
export async function scan(page, { file, all = false, print = true } = {}) {
  const r = await page.evaluate((showAll) => {
    const t = (s) => (s || "").replace(/\s+/g, " ").trim();
    const cssEsc = (x) => (typeof CSS !== "undefined" && CSS.escape ? CSS.escape(x) : String(x).replace(/([^\w-])/g, "\\$1"));
    const vis = (e) => {
      if (!e || !(e.offsetWidth || e.offsetHeight || e.getClientRects?.().length)) return false;
      for (let p = e; p; p = p.parentElement) {
        const cs = typeof getComputedStyle === "function" ? getComputedStyle(p) : null;
        if (cs && (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0)) return false;
      }
      return true;
    };
    const isPhVal = (v) => /^(?:선택|선택\s*항목\s*없음|만점기준)$/.test(t(v));
    const maxFromCounter = (e) => {
      let c = e.parentElement;
      for (let k = 0; k < 3 && c; k++, c = c.parentElement) {
        if (c.querySelectorAll("textarea,[contenteditable=true]").length > 1) break;
        const m = /(?:^|[^\d/.-])\d[\d,]*\s*\/\s*([\d,]+)(?![/\d])/.exec(c.innerText || "");
        if (m) { const n = +m[1].replace(/,/g, ""); if (n >= 50) return n; }
      }
      return 0;
    };
    const labelOf = (e) => {
      const l = e.labels?.[0] || (e.id && document.querySelector(`label[for="${cssEsc(e.id)}"]`));
      if (l && t(l.textContent)) return t(l.textContent);
      const a = e.getAttribute("aria-label") || e.getAttribute("accessible-name") || document.getElementById(e.getAttribute("aria-labelledby") || "")?.textContent || e.getAttribute("title");
      if (t(a)) return t(a);
      const cell = e.closest("td,dd"); const h = cell?.previousElementSibling; if (h && t(h.textContent)) return t(h.textContent);
      let p = e.parentElement;
      for (let i = 0; i < 4 && p && p.querySelectorAll("input,select,textarea").length <= 4; i++, p = p.parentElement) {
        const x = [...p.children].find((c) => !c.contains(e) && /^(LABEL|DT|TH|H\d|SPAN|P|STRONG)$/.test(c.tagName) && t(c.textContent) && t(c.textContent).length < 60);
        if (x) return t(x.textContent);
      }
      return "";
    };
    const radioText = (el) => {
      const own = t(el.textContent); if (own) return own;
      const a = el.getAttribute("aria-label") || (el.getAttribute("aria-labelledby") && document.getElementById(el.getAttribute("aria-labelledby"))?.textContent);
      if (t(a)) return t(a);
      const l = (el.id && document.querySelector(`label[for="${cssEsc(el.id)}"]`)) || el.closest("label");
      return t(l?.textContent);
    };
    let n = document.documentElement.dataset.krSeq ? +document.documentElement.dataset.krSeq : 0;
    const out = [], groups = new Map(), full = [];
    for (const e of document.querySelectorAll("input,select,textarea,[contenteditable=true]")) {
      const type = e.tagName === "SELECT" ? "select" : e.tagName === "TEXTAREA" ? "textarea" : e.isContentEditable ? "rich" : e.type;
      if (type === "hidden" || /recaptcha/.test(e.name || "")) continue;
      const box = type === "radio" || type === "checkbox";
      const lab = box ? e.closest("label") || e.labels?.[0] || e.parentElement : null;
      const shown = vis(e) || (lab && vis(lab)) || (type === "select" && !!e.closest?.(".selectric-wrapper") && vis(e.closest(".selectric-wrapper")));
      if (!e.dataset.krId) e.dataset.krId = "k" + ++n;
      const isSfCombo = type === "text" && (e.getAttribute("role") === "combobox" || (/_input$/.test(e.id || "") && !!document.getElementById(e.id.replace(/_input$/, "_selectButton"))));
      const rawMax = e.maxLength > 0 ? e.maxLength : +(e.dataset?.maxlength || 0);
      const d = { id: e.dataset.krId, name: e.name || e.id || "", type, req: !!(e.required || e.getAttribute("aria-required") === "true" || e.classList?.contains("appRequired")), dis: !!e.disabled, ro: !!e.readOnly, shown,
        w: Math.round(e.getBoundingClientRect().width),
        max: rawMax || (type === "textarea" ? maxFromCounter(e) : 0), ph: e.placeholder || "", dates: e.dataset.dates || "", dtype: e.dataset.type || (isSfCombo ? "combobox" : ""), rel: e.dataset.relTarget || "" };
      if (box) {
        const key = type + (e.name || e.dataset.krId);
        let g = groups.get(key);
        if (!g) { g = { ...d, opts: [], label: "" }; groups.set(key, g); full.push(g); }
        g.shown ||= shown; g.dis &&= d.dis;
        g.opts.push([t(lab?.textContent).slice(0, 30), e.value, e.checked]);
        continue;
      }
      d.label = labelOf(e).slice(0, 50);
      d.val = type === "select" ? (e.value ? t(e.options[e.selectedIndex]?.text) : "") : type === "rich" ? e.innerText : e.value;
      if (type === "select") d.opts = [...e.options].map((o) => [t(o.text), o.value]);
      full.push(d);
    }
    const seenRadios = new Set();
    const pushRadioGroup = (root, rs) => {
      if (!rs.length) return;
      rs.forEach((x) => seenRadios.add(x));
      if (!root.dataset.krId) root.dataset.krId = "k" + ++n;
      const shown = vis(root) || rs.some(vis);
      full.push({
        id: root.dataset.krId,
        name: root.id || root.getAttribute("name") || "",
        type: "radiogroup",
        req: root.getAttribute("aria-required") === "true",
        dis: rs.every((x) => x.disabled || x.getAttribute("aria-disabled") === "true"),
        ro: false,
        shown,
        w: Math.round(root.getBoundingClientRect?.().width || 0),
        max: 0, ph: "", dates: "", dtype: "", rel: "",
        label: labelOf(root).slice(0, 50),
        opts: rs.map((x) => [radioText(x).slice(0, 30), x.getAttribute("value") || "", x.getAttribute("aria-checked") === "true"]),
      });
    };
    for (const rg of document.querySelectorAll('[role="radiogroup"]')) {
      pushRadioGroup(rg, [...rg.querySelectorAll('[role="radio"]')]);
    }
    const orphanGroups = new Map();
    for (const rr of document.querySelectorAll('[role="radio"]')) {
      if (seenRadios.has(rr)) continue;
      const p = rr.parentElement || rr;
      if (!orphanGroups.has(p)) orphanGroups.set(p, []);
      orphanGroups.get(p).push(rr);
    }
    for (const [p, rs] of orphanGroups) pushRadioGroup(p, rs);
    for (const cb of document.querySelectorAll('button[role="combobox"]')) {
      if (!cb.dataset.krId) cb.dataset.krId = "k" + ++n;
      const txt = t(cb.textContent);
      full.push({
        id: cb.dataset.krId,
        name: cb.name || cb.id || "",
        type: "combobox",
        req: cb.getAttribute("aria-required") === "true",
        dis: !!cb.disabled || cb.getAttribute("aria-disabled") === "true",
        ro: false,
        shown: vis(cb),
        w: Math.round(cb.getBoundingClientRect?.().width || 0),
        max: 0, ph: isPhVal(txt) ? txt : "", dates: "", dtype: "", rel: "",
        label: labelOf(cb).slice(0, 50),
        val: txt && !isPhVal(txt) ? txt : "",
      });
    }
    for (const dp of document.querySelectorAll("[ui5-date-picker], ui5-date-picker-xweb-calendar-widget")) {
      if (!dp.dataset.krId) dp.dataset.krId = "k" + ++n;
      const wrap = dp.closest?.("[id]");
      full.push({
        id: dp.dataset.krId,
        name: wrap?.id || dp.id || "",
        type: "ui5date",
        req: dp.hasAttribute("required"),
        dis: dp.hasAttribute("disabled"),
        ro: dp.hasAttribute("readonly"),
        shown: vis(dp) || (wrap ? vis(wrap) : false),
        w: Math.round(dp.getBoundingClientRect?.().width || 0),
        max: 0,
        ph: dp.getAttribute("format-pattern") || dp.getAttribute("placeholder") || "",
        dates: "", dtype: "", rel: "",
        label: t(dp.getAttribute("accessible-name") || dp.getAttribute("title") || labelOf(dp)).slice(0, 50),
        val: dp.value || dp.getAttribute("value") || "",
      });
    }
    for (const zd of document.querySelectorAll('button[data-scope="date-picker"][data-part="trigger"]')) {
      if (!zd.dataset.krId) zd.dataset.krId = "k" + ++n;
      const txt = t(zd.textContent);
      const hasYear = /\b(?:19|20)\d{2}\b/.test(txt);
      full.push({
        id: zd.dataset.krId,
        name: zd.name || zd.id || "",
        type: "datepicker",
        req: zd.getAttribute("aria-required") === "true",
        dis: !!zd.disabled || zd.getAttribute("aria-disabled") === "true",
        ro: false,
        shown: vis(zd),
        w: Math.round(zd.getBoundingClientRect?.().width || 0),
        max: 0,
        ph: hasYear ? "" : txt,
        dates: "", dtype: "", rel: "",
        label: labelOf(zd).slice(0, 50),
        val: hasYear ? txt : "",
      });
    }
    document.documentElement.dataset.krSeq = n;
    for (const d of full) {
      if (!d.shown && !showAll) continue;
      const f = (d.req ? "*" : "") + (d.dis ? "x" : "") + (d.ro ? "ro" : "");
      let s = `${d.id} ${d.name || "-"} ${d.type}${f ? "(" + f + ")" : ""}`;
      if (d.dtype) s += ` <${d.dtype}>`;
      if (d.dates) s += ` ${d.dates.split(" ")[0].split(":")[1] || ""}`;
      if (d.max && d.max < 5000) s += ` max${d.max}`;
      if (d.type === "text" && d.w && d.w <= 320 && d.max >= 500) s += ` (${d.w}px단일행)`;
      if (d.type === "radio" || d.type === "checkbox" || d.type === "radiogroup") s += `${d.label ? ` "${d.label.slice(0, 40)}"` : ""} {${d.opts.map((o) => (o[2] ? "●" : "") + (o[0] || o[1])).join("|")}}`;
      else {
        if (d.label || d.ph) s += ` "${(d.label || d.ph).slice(0, 40)}"`;
        if (d.type === "select" && !d.dis) s += d.opts.length <= 30 ? ` {${d.opts.map((o) => o[0]).join("|").slice(0, 400)}}` : ` [${d.opts.length} opts]`;
        if (d.val) s += ` = ${t(d.val).slice(0, 40)}`;
      }
      out.push(s);
    }
    const heads = [...document.querySelectorAll("h1,h2,h3,legend")].filter(vis).map((h) => t(h.textContent)).filter(Boolean).slice(0, 25);
    const btns = [...new Set([...document.querySelectorAll("button,a.btn,input[type=button],input[type=submit],[role=button]")].filter((b) => vis(b) && b.getAttribute("role") !== "radio" && b.getAttribute("role") !== "combobox" && b.dataset?.scope !== "date-picker").map((b) => t(b.textContent || b.value)).filter((x) => x && x.length < 16))].slice(0, 30);
    return { url: location.href, title: document.title, heads, btns, out, full };
  }, all);
  if (file) await fs.writeFile(file, JSON.stringify(r.full, null, 1), "utf8");
  if (print) console.log([`SCAN ${r.url.split("?")[0]} | ${r.heads.join(" / ")}`, `BUTTONS ${r.btns.join(" | ")}`, "(* 필수, x 비활성, ro 읽기전용, ● 선택됨)", ...r.out].join("\n"));
  return r;
}

// ---- single field operations (all run in-page or through trusted input) ----
export const SEL = (f) => {
  if (/^k\d+$/.test(f)) return `[data-kr-id="${f}"]`;
  if (/^#(?:\d[^\s\[\].>~+,]*|[^\s\[\].>~+,]*:_[^\s\[\].>~+,]*)$/.test(f)) return `[id="${f.slice(1).replace(/"/g, '\\"')}"]`;
  if (/^(?:\d+:[\w.-]*|[\w.-]+:_[\w.-]*)$/.test(f)) return `[id="${f.replace(/"/g, '\\"')}"]`;
  if (/[\[\]#.:> ]/.test(f) && !/^[\w.\[\]-]+$/.test(f)) return f;
  const esc = f.replace(/"/g, '\\"');
  return `[name="${esc}"],[id="${esc}"]`;
};

async function state(page, sel) {
  return page.evaluate((s) => {
    const e = document.querySelector(s); if (!e) return null;
    e.scrollIntoView({ block: "center", behavior: "instant" });
    const t = (x) => (x || "").replace(/\s+/g, " ").trim();
    const ui5 = (e.hasAttribute?.("ui5-date-picker") || e.tagName === "UI5-DATE-PICKER-XWEB-CALENDAR-WIDGET")
      ? e : e.querySelector?.("ui5-date-picker-xweb-calendar-widget, [ui5-date-picker]");
    if (ui5) {
      return {
        v: ui5.value || ui5.getAttribute("value") || "",
        dis: ui5.hasAttribute("disabled"),
        ro: ui5.hasAttribute("readonly"),
        req: ui5.hasAttribute("required"),
        tag: ui5.tagName,
        type: "ui5date",
        max: 0,
        ph: ui5.getAttribute("format-pattern") || ui5.getAttribute("placeholder") || "",
        dateKind: "",
        kind: "ui5date",
        rich: false,
        w: ui5.getBoundingClientRect?.().width || 0,
      };
    }
    if (e.dataset?.scope === "date-picker" && e.dataset?.part === "trigger") {
      const txt = t(e.textContent);
      const hasYear = /\b(?:19|20)\d{2}\b/.test(txt);
      return {
        v: hasYear ? txt : "",
        dis: !!e.disabled || e.getAttribute("aria-disabled") === "true",
        ro: false,
        req: e.getAttribute("aria-required") === "true",
        tag: e.tagName,
        type: "datepicker",
        max: 0,
        ph: hasYear ? "" : txt,
        dateKind: "",
        kind: "zagdate",
        rich: false,
        w: e.getBoundingClientRect?.().width || 0,
      };
    }
    const v = e.tagName === "SELECT" ? (e.value ? e.options[e.selectedIndex]?.text.trim() : "") : e.isContentEditable ? e.innerText : e.value;
    let kind = "";
    const dd = (e.dataset?.dates || "").split(/\s+/)[0]; const [grp, k] = dd.split(":");
    if (k) {
      kind = k;
      if (!/^YMD?$/.test(k)) { const sib = [...document.querySelectorAll("[data-dates]")].map((x) => x.dataset.dates.split(/\s+/)[0].split(":")).find((x) => x[0] === grp && /^YMD?$/.test(x[1])); kind = sib ? sib[1] : ""; }
    }
    let max = e.maxLength > 0 ? e.maxLength : +(e.dataset?.maxlength || 0);
    if (!max && e.tagName === "TEXTAREA") {
      let c = e.parentElement;
      for (let i = 0; i < 3 && c; i++, c = c.parentElement) {
        if (c.querySelectorAll("textarea,[contenteditable=true]").length > 1) break;
        const m = /(?:^|[^\d/.-])\d[\d,]*\s*\/\s*([\d,]+)(?![/\d])/.exec(c.innerText || "");
        if (m) { const n = +m[1].replace(/,/g, ""); if (n >= 50) { max = n; break; } }
      }
    }
    return { v: v ?? "", dis: !!e.disabled, ro: !!e.readOnly, req: !!(e.required || e.getAttribute("aria-required") === "true" || e.classList?.contains("appRequired")), tag: e.tagName, type: e.type, max, ph: e.placeholder || "", dateKind: kind, kind: "", rich: !!e.isContentEditable, w: e.getBoundingClientRect?.().width || 0 };
  }, sel);
}

/** date value {ymd:"2016.03.02", ym:"2016.03"} -> the shape this input expects */
export function fmtDate(d, st = {}) {
  if (!d) return "";
  if (typeof d === "string") d = d.split(".").length === 3 ? { ymd: d, ym: d.split(".").slice(0, 2).join(".") } : { ym: d };
  const hint = st.ph || "";
  const wantDay = st.dateKind === "YMD" || st.type === "date" || /(?:YYYY|yyyy|0000|년).{0,2}(?:MM|mm|00|월).{0,2}(?:DD|dd|00|일)/.test(hint) || /\b(?:19|20)\d{2}\s*[.\-/]\s*\d{2}\s*[.\-/]\s*\d{2}\b/.test(hint) || st.max === 10 || st.max === 8;
  const wantMonth = st.dateKind === "YM" || st.type === "month" || (!wantDay && (/(?:YYYY|yyyy).{0,2}(?:MM|mm)/.test(hint) || /\b(?:19|20)\d{2}\s*[.\-/]\s*\d{2}\b/.test(hint) || st.max === 7 || st.max === 6));
  const raw = wantMonth ? d.ym : d.ymd ?? (wantDay ? null : d.ym);
  if (!raw) return null; // the form needs a day the profile does not have
  const sep = st.type === "date" || st.type === "month" || /(?:[Yy]{4}|0000|(?:19|20)\d{2})\s*-/.test(hint) ? "-" : /(?:[Yy]{4}|(?:19|20)\d{2})\s*\//.test(hint) ? "/" : st.max === 8 || st.max === 6 || /^[Yy]{4}[Mm]{2}/.test(hint) ? "" : ".";
  return raw.split(".").join(sep);
}

async function fire(page, sel) {
  await page.evaluate((s) => { const e = document.querySelector(s); if (e) for (const n of ["input", "change", "blur"]) e.dispatchEvent(new Event(n, { bubbles: true })); }, sel);
}

const digitsOnly = (s) => String(s ?? "").replace(/\D/g, "");
const parseYm = (d) => {
  if (!d) return null;
  const s = typeof d === "string" ? d : d.ymd || d.ym || "";
  const m = /(\d{4})\D+(\d{1,2})/.exec(s);
  return m ? { y: +m[1], m: +m[2], raw: d } : null;
};

async function doUi5Date(page, op, sel, st) {
  if (op.v == null || op.v === "") return "SKIP no value";
  const v = fmtDate(op.v, st);
  if (v === null) return `ASK 일(DD) 필요 — 소스에는 ${op.v.ym ?? op.v}만 있음`;
  if (!v) return "SKIP no value";
  if (st.v && digitsOnly(st.v) === digitsOnly(v)) return "OK already";
  if (st.v && !op.force) return `KEEP 기존값 "${one(st.v).slice(0, 30)}"`;
  const rect = await page.evaluate((s) => {
    const e = document.querySelector(s);
    const ui5 = (e?.hasAttribute?.("ui5-date-picker") || e?.tagName === "UI5-DATE-PICKER-XWEB-CALENDAR-WIDGET")
      ? e : e?.querySelector?.("ui5-date-picker-xweb-calendar-widget, [ui5-date-picker]");
    if (!ui5) return null;
    ui5.scrollIntoView({ block: "center", behavior: "instant" });
    const inner = ui5.shadowRoot?.querySelector("input");
    const r = (inner || ui5).getBoundingClientRect();
    return { x: Math.round(r.left + Math.min(40, r.width / 2)), y: Math.round(r.top + r.height / 2) };
  }, sel);
  if (!rect) return "FAIL ui5-date-picker missing";
  await page.mouse.click(rect.x, rect.y, { label: "focus ui5 datepicker" });
  await page.waitForTimeout(100);
  await page.keyboard.press("Control+a");
  await page.keyboard.press("Backspace");
  await page.keyboard.type(v);
  await page.keyboard.press("Tab");
  await page.waitForTimeout(200);
  const after = await page.evaluate((s) => {
    const e = document.querySelector(s);
    const ui5 = (e?.hasAttribute?.("ui5-date-picker") || e?.tagName === "UI5-DATE-PICKER-XWEB-CALENDAR-WIDGET")
      ? e : e?.querySelector?.("ui5-date-picker-xweb-calendar-widget, [ui5-date-picker]");
    const inner = ui5?.shadowRoot?.querySelector("input");
    return { v: ui5?.value || inner?.value || "", state: ui5?.getAttribute("value-state") || "" };
  }, sel);
  if (after.state === "Error") return `FAIL ui5 value-state=Error "${after.v}"`;
  return digitsOnly(after.v) === digitsOnly(v) ? "OK" : `FAIL readback "${one(after.v)}"`;
}

async function doZagDate(page, op, sel, st) {
  if (op.v == null || op.v === "") return "SKIP no value";
  const vals = Array.isArray(op.v) ? op.v : [op.v];
  const wantDigits = vals.map((x) => digitsOnly(fmtDate(x, { ph: st.ph }) || "")).join("");
  const curDigits = digitsOnly(st.v);
  if (st.v && wantDigits && curDigits.startsWith(wantDigits.slice(0, 6)) && (vals.length < 2 || curDigits.includes(digitsOnly(fmtDate(vals[1], { ph: st.ph }) || "").slice(0, 6)))) return "OK already";
  if (st.v && !op.force) return `KEEP 기존값 "${one(st.v).slice(0, 30)}"`;

  await page.click(sel);
  await page.waitForTimeout(300);
  const popSel = '[data-scope="date-picker"][data-part="content"][data-state="open"]';
  const popInfo = await page.evaluate((ps) => {
    const pop = document.querySelector(ps);
    if (!pop) return null;
    const inps = [...pop.querySelectorAll("input")].map((i, idx) => ({ idx, ph: i.placeholder || "", val: i.value || "" }));
    const hasMonths = [...pop.querySelectorAll('button, [data-part="table-cell-trigger"]')].some((b) => /^\d{1,2}월$/.test((b.textContent || "").trim()));
    return { inps, hasMonths };
  }, popSel);
  if (!popInfo) return "FAIL date-picker popover did not open";

  const formattedList = [];
  for (let i = 0; i < Math.min(popInfo.inps.length, vals.length); i++) {
    const fmt = fmtDate(vals[i], { ph: popInfo.inps[i].ph });
    if (fmt === null) { await page.keyboard.press("Escape").catch(() => {}); return `ASK 일(DD) 필요 — 소스에는 ${vals[i].ym ?? vals[i]}만 있음`; }
    formattedList.push(fmt);
    const tagged = await page.evaluate(({ ps, i }) => {
      const inp = document.querySelector(ps)?.querySelectorAll("input")?.[i];
      if (!inp) return false;
      inp.dataset.krZd = "1";
      return true;
    }, { ps: popSel, i });
    if (tagged) {
      try {
        await page.click('[data-kr-zd="1"]');
        await page.fill('[data-kr-zd="1"]', fmt);
        await page.keyboard.press("Enter");
        await page.waitForTimeout(200);
      } finally {
        await page.evaluate(() => document.querySelector('[data-kr-zd="1"]')?.removeAttribute("data-kr-zd")).catch(() => {});
      }
    }
  }

  const pickMonth = async (ym) => {
    if (!ym) return;
    for (let step = 0; step < 12; step++) {
      const res = await page.evaluate(({ ps, y, m }) => {
        const pop = document.querySelector(ps);
        if (!pop) return "closed";
        const ymTxt = pop.innerText || "";
        const ymMatch = /((?:19|20)\d{2})\s*년/.exec(ymTxt);
        const curY = ymMatch ? +ymMatch[1] : y;
        if (curY !== y) {
          const dir = y < curY ? "prev" : "next";
          const nav = pop.querySelector(`[data-part="${dir}-trigger"]`) || [...pop.querySelectorAll("button")].find((b) => new RegExp(dir === "prev" ? "이전|prev|<|‹" : "다음|next|>|›", "i").test((b.getAttribute("aria-label") || b.textContent || "").trim()));
          if (nav) { nav.click(); return "nav"; }
        }
        const cell = [...pop.querySelectorAll('button, [data-part="table-cell-trigger"]')].find((b) => (b.textContent || "").trim() === `${m}월`);
        if (cell) { cell.click(); return "clicked"; }
        return "missing";
      }, { ps: popSel, y: ym.y, m: ym.m });
      if (res !== "nav") break;
      await page.waitForTimeout(150);
    }
    await page.waitForTimeout(200);
  };

  if (popInfo.hasMonths) {
    for (const v of vals) await pickMonth(parseYm(v));
  } else {
    const stillOpen = await page.evaluate((ps) => !!document.querySelector(ps), popSel);
    if (stillOpen) {
      await page.evaluate((ps) => {
        const selEl = document.querySelector(ps)?.querySelector('[data-selected], [aria-selected="true"]');
        if (selEl) selEl.click();
      }, popSel);
      await page.waitForTimeout(150);
    }
  }
  const openAfter = await page.evaluate((ps) => !!document.querySelector(ps), popSel);
  if (openAfter) await page.keyboard.press("Escape").catch(() => {});
  await page.waitForTimeout(150);
  const after = await page.evaluate((s) => {
    const e = document.querySelector(s);
    return { txt: (e?.textContent || "").replace(/\s+/g, " ").trim(), err: e?.getAttribute("data-error") === "true" };
  }, sel);
  const gotD = digitsOnly(after.txt);
  const expFirst = digitsOnly(formattedList[0] || fmtDate(vals[0], { ph: st.ph }) || "");
  if (after.err) return `FAIL date-picker data-error=true "${after.txt}"`;
  if (!gotD || (expFirst && !gotD.includes(expFirst.slice(0, 6)))) return `FAIL readback "${one(after.txt)}"`;
  if (vals.length > 1) {
    const expSecond = digitsOnly(formattedList[1] || fmtDate(vals[1], { ph: st.ph }) || "");
    if (expSecond && !gotD.slice(6).includes(expSecond.slice(0, 6))) return `FAIL readback "${one(after.txt)}"`;
  }
  return "OK";
}

async function doText(page, op, sel) {
  let st = await state(page, sel);
  if (!st) return op.opt ? "SKIP missing" : "FAIL missing";
  if (st.dis) return op.opt ? "SKIP disabled" : "FAIL disabled";
  if (st.ro) return op.opt ? "SKIP readonly" : "FAIL readonly (외부 인증/검색 선택 칸)";
  if (st.kind === "ui5date") return doUi5Date(page, op, sel, st);
  if (st.kind === "zagdate") return doZagDate(page, op, sel, st);
  let v = op.v;
  if (v == null || v === "") return op.zeroIfRequired && st.req ? doText(page, { ...op, v: "0", zeroIfRequired: false }, sel) : "SKIP no value";
  if (op.date) { v = fmtDate(v, st); if (v === null) return `ASK 일(DD) 필요 — 소스에는 ${op.v.ym ?? op.v}만 있음`; }
  v = String(v ?? "");
  if (v === "") return op.zeroIfRequired && st.req ? doText(page, { ...op, v: "0", zeroIfRequired: false }, sel) : "SKIP no value";
  if (st.type === "number") v = v.replace(/[^\d.-]/g, "");
  let note = "";
  if (st.tag === "INPUT" && v.includes("\n")) {
    if (v.length > 120 && !op.forceLong) return `ASK 단일행 <input>(${Math.round(st.w)}px)에 장문(${v.length}자) — c.shortRole 등 한 줄 요약 사용 필요`;
    v = v.replace(/\s*\n\s*/g, " "); note = " (단일행 칸: 줄바꿈→공백)";
  }
  const norm = (s) => String(s).replace(/\r\n/g, "\n").trim();
  if (norm(st.v) === norm(v)) return "OK already";
  if (norm(st.v) && !op.force) return `KEEP 기존값 "${one(st.v).slice(0, 30)}"`;
  if (st.max && v.length > st.max) return `ASK 길이 초과 ${v.length}/${st.max} — 임의 축약 금지`;
  try { if (st.rich) { await page.click(sel); await page.keyboard.paste(v); } else await page.fill(sel, v); }
  catch { // zero-size/covered input: native setter keeps React/Vue in sync
    await page.evaluate(({ s, v }) => { const e = document.querySelector(s); const p = e.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement; Object.getOwnPropertyDescriptor(p.prototype, "value").set.call(e, v); }, { s: sel, v });
  }
  if (!st.rich) await fire(page, sel);
  st = await state(page, sel);
  const got = norm(st?.v ?? ""), digits = (s) => s.replace(/\D/g, "");
  if (got === norm(v) || (op.date && digits(got) === digits(v)) || (st?.type === "number" && +got === +v)) return "OK" + note;
  return `FAIL readback "${one(got).slice(0, 40)}" (${got.length}/${v.length}자)`;
}

async function doRadio(page, op) {
  const prep = await page.evaluate(({ f, s, v, opt, force }) => {
    const t = (x) => (x || "").replace(/\s+/g, "").trim();
    const cssEsc = (x) => (typeof CSS !== "undefined" && CSS.escape ? CSS.escape(x) : String(x).replace(/([^\w-])/g, "\\$1"));
    const byId = /^k\d+$/.test(f) ? document.querySelector(`[data-kr-id="${f}"]`) : null;
    const name = byId ? byId.name : f;
    const want = [].concat(v).map(t);
    const xs = name ? [...document.querySelectorAll('input[type="radio"],input[type="checkbox"]')].filter((e) => e.name === name) : byId ? [byId] : [];
    if (xs.length) {
      const lab = (e) => e.closest("label") || e.labels?.[0] || (e.id && document.querySelector(`label[for="${cssEsc(e.id)}"]`)) || e.parentElement;
      const hit = xs.find((e) => want.includes(e.value) || want.includes(t(lab(e)?.textContent)));
      if (!hit) return { r: `FAIL no option ${want} in ${xs.map((e) => t(lab(e)?.textContent)).join("|")}` };
      if (hit.checked) return { r: "OK already" };
      const cur = xs.find((e) => e.checked);
      if (cur && hit.type === "radio" && !force) return { r: `KEEP 기존값 "${t(lab(cur)?.textContent)}"` };
      if (hit.disabled) return { r: opt ? "SKIP disabled" : "FAIL disabled" };
      const l = lab(hit); l.scrollIntoView({ block: "center", behavior: "instant" }); l.click();
      if (!hit.checked) hit.click();
      if (hit.checked) return { r: "OK" };
      hit.dataset.krRad = "1";
      return { kind: "native", wait: true };
    }
    // ARIA custom radios (Radix/Greeting button[role="radio"], SAP SF a[role="radio"]): exact match only (never .includes: 학사 != 전문학사)
    const root = byId || document.querySelector(s);
    const rs = root ? (root.getAttribute("role") === "radio" ? [root] : [...root.querySelectorAll('[role="radio"]')]) : [];
    if (!rs.length) return { r: opt ? "SKIP missing" : "FAIL missing" };
    const lblOf = (e) => {
      const own = t(e.textContent); if (own) return own;
      const a = e.getAttribute("aria-label") || (e.getAttribute("aria-labelledby") && document.getElementById(e.getAttribute("aria-labelledby"))?.textContent);
      if (t(a)) return t(a);
      const l = (e.id && document.querySelector(`label[for="${cssEsc(e.id)}"]`)) || e.closest("label");
      return t(l?.textContent);
    };
    const hit = rs.find((e) => want.includes(lblOf(e)) || want.includes(t(e.getAttribute("value"))));
    if (!hit) return { r: `FAIL no option ${want} in ${rs.map(lblOf).join("|")}` };
    if (hit.getAttribute("aria-checked") === "true") return { r: "OK already" };
    const cur = rs.find((e) => e.getAttribute("aria-checked") === "true");
    if (cur && !force) return { r: `KEEP 기존값 "${lblOf(cur)}"` };
    if (hit.disabled || hit.getAttribute("aria-disabled") === "true") return { r: opt ? "SKIP disabled" : "FAIL disabled" };
    hit.scrollIntoView({ block: "center", behavior: "instant" });
    hit.dataset.krRad = "1";
    return { kind: "aria", wait: true };
  }, { f: op.f, s: SEL(op.f), v: op.v, opt: !!op.opt, force: !!op.force });
  if (prep.r) return prep.r;
  try {
    await page.click('[data-kr-rad="1"]').catch(() => page.evaluate(() => document.querySelector('[data-kr-rad="1"]')?.click()));
    await page.waitForTimeout(120);
    const ok = await page.evaluate((kind) => {
      const e = document.querySelector('[data-kr-rad="1"]');
      return kind === "native" ? !!e?.checked : e?.getAttribute("aria-checked") === "true";
    }, prep.kind);
    return ok ? "OK" : "FAIL click had no effect";
  } finally {
    await page.evaluate(() => document.querySelector('[data-kr-rad="1"]')?.removeAttribute("data-kr-rad")).catch(() => {});
  }
}

async function doSelect(page, op, sel) {
  for (let i = 0; i < 8; i++) { // dependent selects enable late
    const s = await page.evaluate((s) => {
      const e = document.querySelector(s); if (!e) return null;
      return { tag: e.tagName, role: e.getAttribute("role"), dis: !!e.disabled || e.getAttribute("aria-disabled") === "true" };
    }, sel);
    if (s && !s.dis) break;
    if (!s && op.opt && i > 1) return "SKIP missing"; await page.waitForTimeout(150);
  }
  const info = await page.evaluate((s) => {
    const e = document.querySelector(s); if (!e) return { err: "missing" };
    const dis = !!e.disabled || e.getAttribute("aria-disabled") === "true";
    if (dis) return { err: "disabled" };
    const sfBtn = /_input$/.test(e.id || "") ? document.getElementById(e.id.replace(/_input$/, "_selectButton")) : null;
    if (e.tagName === "SELECT") return { kind: "native" };
    if (e.getAttribute("role") === "combobox" || sfBtn) return { kind: "combo", id: e.id || "", sfBtnId: sfBtn?.id || "", owns: e.getAttribute("aria-controls") || e.getAttribute("aria-owns") || "" };
    return { err: "not a select/combobox" };
  }, sel);
  if (info.err) return op.opt ? `SKIP ${info.err}` : `FAIL ${info.err}`;

  if (info.kind === "native") {
    const r = await page.evaluate(({ s, v, force }) => {
      const e = document.querySelector(s); if (!e) return "FAIL missing"; if (e.disabled) return "FAIL disabled";
      const t = (x) => (x || "").replace(/\s+/g, "").trim();
      const os = [...e.options];
      const wants = [].concat(v).map((x) => t(String(x)));
      const badSub = (txt, w) => {
        if (txt === w) return false;
        const pairs = [["학사", "전문학사"], ["대상", "비대상"], ["정규직", "비정규직"], ["군필", "미필"], ["주전공", "부전공"]];
        for (const [a, b] of pairs) if (w === a && txt.includes(b)) return true;
        for (const pre of ["비", "미", "전문", "부", "준"]) if (txt.includes(pre + w)) return true;
        return false;
      };
      let o;
      for (const w of wants) { o = os.find((x) => t(x.text) === w || x.value === w); if (o) break; }
      if (!o) for (const w of wants) { o = os.find((x) => x.value && t(x.text).includes(w) && !badSub(t(x.text), w)); if (o) break; }
      if (!o) return `FAIL no option ${v} in ${os.map((x) => x.text.trim()).slice(0, 25).join("|")}`;
      if (e.value === o.value) return "OK already";
      if (e.value && !force) return `KEEP 기존값 "${e.options[e.selectedIndex].text.trim()}"`;
      return { value: o.value };
    }, { s: sel, v: op.v, force: !!op.force });
    if (typeof r === "string") return op.opt && /missing|disabled/.test(r) ? r.replace("FAIL", "SKIP") : r;
    try { await page.selectOption(sel, r.value); }
    catch { await page.evaluate(({ s, val }) => { const e = document.querySelector(s); if (e) e.value = val; }, { s: sel, val: r.value }); }
    await fire(page, sel);
    await page.evaluate((s) => {
      const e = document.querySelector(s);
      if (e && typeof window.$ === "function" && window.$.fn?.selectric && window.$(e).data("selectric")) window.$(e).selectric("refresh");
    }, sel);
    const after = await page.evaluate((s) => document.querySelector(s)?.value, sel);
    return after === r.value ? "OK" : `FAIL readback ${after}`;
  }

  // Custom ARIA combobox (Greeting button[role="combobox"] / SAP SF *_input + *_selectButton)
  const curState = await page.evaluate(({ s, v, force }) => {
    const e = document.querySelector(s);
    const t = (x) => (x || "").replace(/\s+/g, "").trim();
    const raw = e?.tagName === "INPUT" ? e.value : e?.textContent;
    const cur = (raw || "").replace(/\s+/g, " ").trim();
    const isPh = /^(?:선택|선택\s*항목\s*없음|만점기준)$/.test(cur);
    const wants = [].concat(v).map((x) => t(String(x)));
    if (cur && !isPh && wants.includes(t(cur))) return "OK already";
    if (cur && !isPh && !force) return `KEEP 기존값 "${cur.slice(0, 30)}"`;
    e?.scrollIntoView({ block: "center", behavior: "instant" });
    return "";
  }, { s: sel, v: op.v, force: !!op.force });
  if (curState) return curState;

  if (info.sfBtnId) {
    await page.evaluate((id) => { const b = document.getElementById(id); b?.scrollIntoView({ block: "center", behavior: "instant" }); b?.click(); }, info.sfBtnId);
  } else {
    await page.click(sel);
  }

  let pickRes = null;
  for (let i = 0; i < 10; i++) {
    await page.waitForTimeout(200);
    pickRes = await page.evaluate(({ owns, id, v }) => {
      const t = (x) => (x || "").replace(/\s+/g, "").trim();
      const vis = (e) => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects?.().length));
      const badSub = (txt, w) => {
        if (txt === w) return false;
        const pairs = [["학사", "전문학사"], ["대상", "비대상"], ["정규직", "비정규직"], ["군필", "미필"], ["주전공", "부전공"]];
        for (const [a, b] of pairs) if (w === a && txt.includes(b)) return true;
        for (const pre of ["비", "미", "전문", "부", "준"]) if (txt.includes(pre + w)) return true;
        return false;
      };
      const prefix = id.replace(/_input$/, "");
      let root = owns ? document.getElementById(owns) : null;
      if (!root || !vis(root)) {
        const ls = [...document.querySelectorAll('ul.sf-list-select, [role="listbox"]')].filter(vis);
        root = (prefix && ls.find((l) => l.id && l.id.startsWith(prefix))) || ls[ls.length - 1] || document;
      }
      const opts = [...root.querySelectorAll('[role="option"], ul.sf-list-select li, [role="listbox"] li')].filter(vis);
      if (!opts.length) return { wait: true };
      const wants = [].concat(v).map((x) => t(String(x)));
      let hit;
      for (const w of wants) { hit = opts.find((o) => t(o.textContent) === w || o.getAttribute("value") === w); if (hit) break; }
      if (!hit) for (const w of wants) { hit = opts.find((o) => t(o.textContent).includes(w) && !badSub(t(o.textContent), w)); if (hit) break; }
      if (!hit) return { ok: false, opts: opts.map((o) => (o.textContent || "").replace(/\s+/g, " ").trim()).slice(0, 25) };
      hit.scrollIntoView({ block: "center", behavior: "instant" });
      hit.dataset.krOpt = "1";
      return { ok: true, chosen: (hit.textContent || "").replace(/\s+/g, " ").trim() };
    }, { owns: info.owns, id: info.id, v: op.v });
    if (!pickRes.wait) break;
  }
  if (!pickRes?.ok) {
    await page.keyboard.press("Escape").catch(() => {});
    return `FAIL no option ${op.v} in ${(pickRes?.opts || []).join("|")}`;
  }
  try {
    await page.click('[data-kr-opt="1"]').catch(() => page.evaluate(() => document.querySelector('[data-kr-opt="1"]')?.click()));
  } finally {
    await page.evaluate(() => document.querySelector('[data-kr-opt="1"]')?.removeAttribute("data-kr-opt")).catch(() => {});
  }
  await page.waitForTimeout(200);
  const after = await page.evaluate((s) => {
    const e = document.querySelector(s);
    const raw = e?.tagName === "INPUT" ? e.value : e?.textContent;
    return (raw || "").replace(/\s+/g, " ").trim();
  }, sel);
  const norm = (x) => String(x || "").replace(/\s+/g, "").trim();
  return norm(after) === norm(pickRes.chosen) || [].concat(op.v).some((w) => norm(after) === norm(w)) ? "OK" : `FAIL readback "${one(after)}"`;
}

/** Search-and-pick widgets, incl. Midas collapsed (width 0) search inputs and async autocompletes. */
async function doSearch(page, op) {
  const sel = SEL(op.f);
  const pre = await page.evaluate(({ s, v, done }) => {
    document.activeElement?.blur?.();
    const e = document.querySelector(s); if (!e) return { r: "missing" }; if (e.disabled) return { r: "disabled" };
    const w = e.closest(".search") || e.parentElement; const t = (x) => (x || "").replace(/\s+/g, " ").trim();
    const d = done ? document.querySelector(done) : null; // text left over from a failed search is not a pick
    const picked = d?.value || (d ? "" : e.value) || t(w.querySelector("label .label, .selected, .searchValue")?.textContent);
    if (picked && t(picked).toLowerCase().includes(String(v).toLowerCase())) return { r: "already" };
    const isMidas = e.type === "search" || !!e.closest(".search");
    const l = w.querySelector("label") || w; l.scrollIntoView({ block: "center", behavior: "instant" });
    const b = (isMidas ? l : e).getBoundingClientRect(); return { x: Math.round(b.left + b.width / 2), y: Math.round(b.top + b.height / 2), isMidas };
  }, { s: sel, v: op.v, done: op.done || "" });
  if (pre.r === "already") return "OK already";
  if (pre.r) return op.opt ? `SKIP ${pre.r}` : `FAIL ${pre.r}`;
  await page.keyboard.press("Escape").catch(() => {}); // close any datepicker layer covering the widget
  await page.mouse.click(pre.x, pre.y, { label: "open search field" });
  const wide = () => page.evaluate((s) => (document.querySelector(s)?.getBoundingClientRect().width || 0) > 0, sel);
  for (let i = 0; i < 6 && !(await wide()); i++) await page.waitForTimeout(100);
  if (await wide()) {
    await page.fill(sel, op.v);
    if (pre.isMidas) await page.press(sel, "Enter");
  } else {
    await page.evaluate((s) => document.querySelector(s)?.focus(), sel);
    await page.keyboard.insertText(op.v);
    if (pre.isMidas) await page.keyboard.press("Enter");
  }
  let last = "", pressedFallback = false;
  for (let i = 0; i < 20; i++) {
    await page.waitForTimeout(200);
    last = await page.evaluate(({ s, v, direct, hint }) => {
      const t = (x) => (x || "").replace(/\s+/g, " ").trim().toLowerCase();
      const e = document.querySelector(s);
      const w = e?.closest(".search") || e?.parentElement?.parentElement;
      const shown = (b) => b.offsetWidth > 0;
      const q = ".searchResultList button, .ui-autocomplete li, .ui-menu-item, ul.sf-list-select li, [role=listbox] [role=option], [role=option]";
      let bs = [...(w?.querySelectorAll(q) || [])].filter(shown);
      if (!bs.length) bs = [...document.querySelectorAll(q)].filter(shown);
      const target = t(v), hintN = t(hint);
      const name = (b) => t(b.getAttribute("title") || b.textContent);
      // 1) exact full match  2) exact leaf-child match (e.g. <span>광주숭일고등학교</span><span>광주</span>)  3) direct entry if opted in
      let hit = bs.find((b) => name(b) === target);
      if (!hit) {
        const leafHits = bs.filter((b) => [...b.querySelectorAll("*")].some((c) => c.children.length === 0 && t(c.textContent) === target));
        hit = (hintN && leafHits.find((b) => name(b).includes(hintN))) || (leafHits.length === 1 ? leafHits[0] : null);
      }
      let isDirect = false;
      if (!hit && direct) {
        hit = bs.find((b) => /직접\s*입력/.test(b.textContent || ""));
        isDirect = !!hit;
      }
      if (!hit) return bs.length ? `후보 ${bs.slice(0, 12).map(name).join("|")}` : "";
      hit.scrollIntoView({ block: "center", behavior: "instant" });
      const inner = isDirect ? hit.querySelector("button, a") : null;
      (inner || hit).click();
      if (isDirect && typeof window.$ === "function" && e && !window.$(e).data("confirmed")) hit.click();
      return "picked";
    }, { s: sel, v: op.pick || op.v, direct: !!op.direct, hint: op.hint || "" });
    if (last === "picked") {
      await page.waitForTimeout(200);
      await page.evaluate((s) => document.querySelector(s)?.blur?.(), sel);
      await page.waitForTimeout(200);
      const kept = await page.evaluate(({ s, done }) => {
        const e = document.querySelector(s);
        const w = e?.closest(".search") || e?.parentElement;
        const d = done ? document.querySelector(done) : null;
        return ((d?.value || (d ? "" : e?.value) || w?.querySelector("label .label, .selected, .searchValue")?.textContent) || "").trim();
      }, { s: sel, done: op.done || "" });
      return kept ? "OK" : "FAIL blur 후 값 초기화됨";
    }
    if (!last && !pre.isMidas && !pressedFallback && i === 2) {
      pressedFallback = true;
      await page.press(sel, "Enter").catch(() => {});
    }
    if (last && i > 4) break;
  }
  return `FAIL 정확히 일치하는 결과 없음 ${last}`; // never auto-pick a near match (조선대학교 vs 조선대학교 보건대학원)
}

/** Ensure row `next` exists by clicking the add button that belongs to `base`'s section. */
async function doRow(page, op) {
  const has = () => page.evaluate((s) => !!document.querySelector(s), SEL(op.next));
  if (await has()) return "OK already";
  const counts = () => page.evaluate(() => {
    const c = {};
    for (const e of document.querySelectorAll("[name]")) {
      const m = /^([a-zA-Z0-9_.]+?)(?:\[(\d+)\]|\.(\d+)\.)/.exec(e.name);
      if (m) c[m[1]] = Math.max(c[m[1]] ?? 0, +(m[2] ?? m[3]) + 1);
    }
    return c;
  });
  const before = await counts();
  for (let k = 0; k < 2; k++) {
    const clicked = await page.evaluate(({ b, btn, k }) => {
      const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
      const vis = (x) => x.offsetWidth > 0 && !x.disabled;
      if (btn) {
        const bySel = (() => { try { return document.querySelector(btn); } catch { return null; } })();
        const target = (bySel && vis(bySel)) ? bySel : [...document.querySelectorAll("button,a,[role=button]")].filter(vis).find((x) => clean(x.textContent) === clean(btn));
        if (!target) return false;
        target.scrollIntoView({ block: "center", behavior: "instant" }); target.click(); return true;
      }
      const base = document.querySelector(b); if (!base) return false;
      const isAdd = (x) => {
        if (/_addRowBtn$/.test(x.id || "")) return true;
        const txt = clean(x.textContent);
        if (/전공\s*추가/.test(txt) || /college/i.test(x.className || "")) return false;
        return /\bbtn-?add\b/i.test(x.className || "") || /^[^\w가-힣]*\s*(?:항목\s*)?추가(?:하기)?$/.test(txt);
      };
      const bs = [...document.querySelectorAll("button,a,[role=button]")].filter((x) => vis(x) && isAdd(x));
      const after = bs.filter((x) => base.compareDocumentPosition(x) & 4), prev = bs.filter((x) => base.compareDocumentPosition(x) & 2).reverse();
      const c = [after[0], prev[0]].filter(Boolean)[k]; if (!c) return false;
      c.scrollIntoView({ block: "center", behavior: "instant" }); c.click(); return true;
    }, { b: SEL(op.base), btn: op.btn || "", k });
    if (!clicked) continue;
    for (let i = 0; i < 8; i++) { await page.waitForTimeout(120); if (await has()) return "OK"; }
    const now = await counts(); const wrong = Object.keys(now).filter((x) => now[x] > (before[x] ?? 0));
    if (wrong.length) return `FAIL 다른 섹션(${wrong})에 행이 추가됨 — 해당 빈 행을 삭제 후 add 버튼을 직접 지정`;
  }
  return "FAIL add 버튼을 찾지 못함";
}

/**
 * ops: [{t:"text"|"radio"|"select"|"search"|"row"|"wait", f:<name | kN | css>, v, date?, opt?, force?}]
 * Every op runs even if an earlier one failed; stdout lists only what needs attention.
 */
export async function fill(page, ops) {
  const res = [];
  for (const op of ops) {
    let r;
    try {
      const sel = op.f ? SEL(op.f) : "";
      r = op.t === "text" ? await doText(page, op, sel) : op.t === "radio" ? await doRadio(page, op) : op.t === "select" ? await doSelect(page, op, sel)
        : op.t === "search" ? await doSearch(page, op) : op.t === "row" ? await doRow(page, op) : op.t === "wait" ? (await page.waitForTimeout(op.v), "OK") : `FAIL unknown op ${op.t}`;
      if (op.t === "radio" || op.t === "select") await page.waitForTimeout(80);
    } catch (e) { r = `FAIL ${one(e.message).slice(0, 140)}`; }
    res.push({ f: op.f || op.next || op.t, r });
  }
  const ok = res.filter((x) => x.r.startsWith("OK")).length;
  console.log(`FILL ${ok}/${res.length} OK`);
  for (const x of res) if (!x.r.startsWith("OK") || /줄바꿈/.test(x.r)) if (!x.r.startsWith("SKIP")) console.log(`  ${x.f}: ${x.r}`);
  return res;
}

/** Required, enabled, visible fields that are still empty. */
export async function missing(page) {
  const m = await page.evaluate(() => {
    const s = new Set();
    const isCL = (e) => /introduction|sfiAns|coverLetter/i.test(e.name || "");
    const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects?.().length);
    for (const e of document.querySelectorAll("input,select,textarea")) {
      if (!(e.required || e.getAttribute("aria-required") === "true" || e.classList?.contains("appRequired")) || e.disabled || e.type === "hidden" || isCL(e)) continue;
      const v = e.offsetWidth > 0;
      if (e.type === "radio" || e.type === "checkbox") { if (![...document.querySelectorAll("input")].some((r) => r.name === e.name && r.checked)) s.add(e.name); }
      else if (!e.value && e.type !== "search") s.add((e.name || e.dataset?.krId || e.type) + (v ? "" : "(숨김)"));
    }
    for (const dp of document.querySelectorAll("[ui5-date-picker][required], ui5-date-picker-xweb-calendar-widget[required]")) {
      if (!dp.hasAttribute("disabled") && !(dp.value || dp.getAttribute("value"))) s.add((dp.getAttribute("accessible-name") || dp.getAttribute("title") || dp.closest?.("[id]")?.id || "ui5date") + (vis(dp) ? "" : "(숨김)"));
    }
    for (const rg of document.querySelectorAll('[role="radiogroup"][aria-required="true"]')) {
      const rs = [...rg.querySelectorAll('[role="radio"]')];
      if (rs.length && !rs.some((r) => r.getAttribute("aria-checked") === "true")) s.add((rg.getAttribute("aria-label") || rg.id || rg.dataset?.krId || "radiogroup") + (vis(rg) ? "" : "(숨김)"));
    }
    for (const er of document.querySelectorAll('[data-error="true"], [aria-invalid="true"]')) {
      if (!vis(er) || isCL(er)) continue;
      const k = er.name || er.id || er.dataset?.krId || (er.textContent || "").replace(/\s+/g, " ").trim().slice(0, 30);
      if (k) s.add(k + "(오류)");
    }
    return [...s];
  });
  console.log(m.length ? `MISSING 필수 ${m.length}: ${m.join(", ")}` : "MISSING 없음");
  return m;
}

/** Click 임시저장/다음/저장 (or a step tab) and drive the confirm dialogs. Refuses any submit control. */
export async function press(page, text, { rounds = 12 } = {}) {
  if (SUBMIT_RE.test(text)) throw new Error("BLOCKED: 최종제출 계열 버튼은 누르지 않음");
  const head = () => page.evaluate(() => `${location.pathname}|${[...document.querySelectorAll("h1")].map((h) => h.textContent.trim()).join("/")}`);
  const h0 = await head();
  const prep = await page.evaluate(({ x, submitSrc }) => {
    const subRe = new RegExp(submitSrc);
    const norm = (s) => (s || "").replace(/\s+/g, "").trim();
    const vis = (e) => {
      if (!e || !(e.offsetWidth > 0 || e.offsetHeight > 0)) return false;
      for (let p = e; p; p = p.parentElement) {
        const cs = typeof getComputedStyle === "function" ? getComputedStyle(p) : null;
        if (cs && (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0)) return false;
      }
      return true;
    };
    const isDis = (b) => !!b.disabled || b.getAttribute("aria-disabled") === "true";
    // buttons already visible on the page are never dialog buttons, even when they read "저장" or "확인"
    for (const b of document.querySelectorAll("button,a,[role=button]")) { delete b.dataset.krOld; if (vis(b)) b.dataset.krOld = "1"; }
    const msgSel = '[role=status],[role=alert],[data-scope=toast],[data-sonner-toast],[class*=toast],[class*=alert],[class*=message],[class*=banner]';
    const oldMsgs = [...document.querySelectorAll(msgSel)].filter(vis).map((e) => (e.innerText || e.textContent || "").replace(/\s+/g, " ").trim()).filter(Boolean);
    const bs = [...document.querySelectorAll("button,a,input[type=button],[role=button]")].filter((b) => vis(b) && norm(b.textContent || b.value) === norm(x));
    const b = bs[bs.length - 1];
    if (!b) return { status: "missing", oldMsgs };
    const bTxt = (b.textContent || b.value || "").replace(/\s+/g, " ").trim();
    if (subRe.test(bTxt)) return { status: "blocked", bTxt, oldMsgs };
    if (isDis(b)) return { status: "disabled", bTxt, oldMsgs };
    b.dataset.krPressed = "1";
    b.scrollIntoView({ block: "center", behavior: "instant" });
    b.click();
    return { status: "clicked", bTxt, oldMsgs };
  }, { x: text, submitSrc: SUBMIT_RE.source });
  if (prep.status === "blocked") throw new Error(`BLOCKED: 최종제출 계열 버튼("${prep.bTxt}")은 누르지 않음`);
  if (prep.status === "missing") { console.log(`PRESS ${text}: 버튼 없음`); return { ok: false, msgs: [] }; }
  if (prep.status === "disabled") { console.log(`PRESS ${text}: 비활성 상태 (변경사항 없음 또는 저장 완료)`); return { ok: false, disabled: true, msgs: [], moved: false }; }
  const oldSet = new Set(prep.oldMsgs || []);
  const msgs = []; let idle = 0;
  try {
    for (let i = 0; i < rounds && idle < 6; i++) {
      await page.waitForTimeout(400);
      const m = await page.evaluate(({ src, submitSrc, oldList }) => {
        const re = new RegExp(src), subRe = new RegExp(submitSrc);
        const oldSet = new Set(oldList);
        const vis = (e) => {
          if (!e || !(e.offsetWidth > 0 && e.offsetHeight > 0)) return false;
          for (let p = e; p; p = p.parentElement) {
            const cs = typeof getComputedStyle === "function" ? getComputedStyle(p) : null;
            if (cs && (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0)) return false;
          }
          return true;
        };
        const bs = [...document.querySelectorAll("button,a,[role=button]")].filter((b) => vis(b) && !b.dataset.krOld && /^(확인|예|저장|닫기)$/.test((b.textContent || "").trim()));
        const b = bs[bs.length - 1];
        if (b) {
          const msg = (b.closest("[role=dialog],[class*=modal],[class*=layer],[class*=popup],[class*=alert],[class*=dialog]") || b.parentElement?.parentElement || b).innerText.replace(/\s+/g, " ").trim().slice(0, 160);
          if (re.test(msg) || subRe.test((b.textContent || "").trim())) return { stop: msg };
          b.click();
          return { msg };
        }
        const msgSel = '[role=status],[role=alert],[data-scope=toast],[data-sonner-toast],[class*=toast],[class*=alert],[class*=message],[class*=banner]';
        const fresh = [...document.querySelectorAll(msgSel)].filter(vis).map((e) => (e.innerText || e.textContent || "").replace(/\s+/g, " ").trim()).filter((x) => x && !oldSet.has(x));
        if (fresh.length) return { toasts: fresh };
        return null;
      }, { src: SUBMIT_MSG_RE.source, submitSrc: SUBMIT_RE.source, oldList: [...oldSet] }).catch(() => ({ nav: true }));
      if (m?.stop) { console.log(`PRESS ${text}: STOP 제출 확인창으로 보임 — "${m.stop}"`); return { ok: false, msgs, blocked: true }; }
      if (m?.msg) { msgs.push(m.msg); idle = 0; }
      else if (m?.toasts) {
        let added = false;
        for (const tm of m.toasts) { if (!oldSet.has(tm)) { oldSet.add(tm); msgs.push(tm.slice(0, 160)); added = true; } }
        idle = added ? 0 : idle + 1;
      } else idle++;
      if (!m && (await head().catch(() => h0)) !== h0) break;
    }
    await page.waitForLoadState("load").catch(() => {});
    const post = await page.evaluate(() => {
      const btn = document.querySelector('[data-kr-pressed="1"]');
      const btnDisabledAfter = !!btn && (!!btn.disabled || btn.getAttribute("aria-disabled") === "true");
      const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects?.().length);
      const isCL = (e) => /introduction|sfiAns|coverLetter/i.test(e.name || "");
      const errCount = [...document.querySelectorAll('[data-error="true"], [aria-invalid="true"]')].filter((e) => vis(e) && !isCL(e)).length;
      return { btnDisabledAfter, errCount };
    }).catch(() => ({ btnDisabledAfter: false, errCount: 0 }));
    const h1 = await head(); const txt = msgs.join(" ");
    const bad = /필수|입력해|선택해|실패|오류|만료|로그인/.test(txt);
    const ok = !bad && post.errCount === 0 && (h1 !== h0 || /저장(?:했|되었|완료|은\s*\d+일)|초안이\s*저장|완료/.test(txt) || post.btnDisabledAfter);
    console.log(`PRESS ${text}: ${ok ? "OK" : "확인 필요"} ${h1 !== h0 ? `→ ${h1.split("|")[1]}` : ""} ${post.errCount ? `(오류 ${post.errCount}건)` : ""} ${msgs.map((m) => `[${m}]`).join(" ")}`);
    return { ok, msgs, moved: h1 !== h0, errCount: post.errCount };
  } finally {
    await page.evaluate(() => document.querySelector('[data-kr-pressed="1"]')?.removeAttribute("data-kr-pressed")).catch(() => {});
  }
}

/** 자기소개서 문항 + 분량 + 필드맵 (apply-batch의 batch_state에도 그대로 사용). */
export async function prompts(page, { file, company = "", role = "", date = "" } = {}) {
  const r = await page.evaluate(() => {
    const t = (s) => (s || "").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n").trim();
    const cssEsc = (x) => (typeof CSS !== "undefined" && CSS.escape ? CSS.escape(x) : String(x).replace(/([^\w-])/g, "\\$1"));
    const vis = (e) => !!(e && (e.offsetWidth > 0 || e.getClientRects?.().length > 0));
    let tas = [...document.querySelectorAll("textarea,[contenteditable=true]")].filter((e) => !/recaptcha/.test(e.name || "") && (vis(e) || /introduction|sfiAns|cover|essay/i.test(e.name || e.id || "")) && !/experienceBuilder/.test(e.name || ""));
    const clOnly = tas.filter((e) => /coverLetter|introduction|sfiAns|cover|essay/i.test(e.name || e.id || ""));
    if (clOnly.length) tas = clOnly;
    const isNoise = (x) => /^\d[\d,]*\s*(?:\/\s*[\d,]+)?\s*(?:자|byte)?$/i.test(x) || /^답변의\s*길이는\s*[\d,]+\s*자\s*이내여야\s*합니다\.?$/.test(x);
    const dedupChunks = (arr) => {
      const out = [];
      for (const raw of arr) {
        const x = t(raw);
        if (!x || isNoise(x)) continue;
        if (out.some((y) => y === x || y.includes(x))) continue;
        for (let j = out.length - 1; j >= 0; j--) if (x.includes(out[j])) out.splice(j, 1);
        out.push(x);
      }
      return out;
    };
    const qs = tas.map((ta, i) => {
      let c = ta.parentElement;
      for (let k = 0; k < 5 && c; k++) {
        const p = c.parentElement;
        if (!p || p.querySelectorAll("textarea,[contenteditable=true]").length > 1) break;
        const cleaned = t(c.innerText || "").replace(/\b\d[\d,]*\s*\/\s*[\d,]+\b/g, "").trim();
        if (cleaned.length > 15) break;
        c = p;
      }
      const lblEl = ta.labels?.[0] || (ta.id && document.querySelector(`label[for="${cssEsc(ta.id)}"]`)) || (ta.getAttribute("aria-labelledby") && document.getElementById(ta.getAttribute("aria-labelledby")));
      const labelTxt = t(lblEl?.innerText || lblEl?.textContent || ta.getAttribute("aria-label") || "");
      const fromContainer = [];
      if (c) {
        const w = document.createTreeWalker(c, NodeFilter.SHOW_TEXT); let n;
        while ((n = w.nextNode())) {
          if (ta.contains(n) || !(ta.compareDocumentPosition(n) & 2)) continue;
          const p = n.parentElement; if (!p || !vis(p) || /^(SCRIPT|STYLE|OPTION|BUTTON)$/.test(p.tagName)) continue;
          const d = t(n.data); if (d) fromContainer.push(d);
        }
      }
      let q = dedupChunks(labelTxt && (labelTxt.length > 12 || !fromContainer.length) ? [labelTxt] : fromContainer).join("\n");
      if (!q) {
        const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const before = []; let n;
        while ((n = w.nextNode())) {
          if (!(ta.compareDocumentPosition(n) & 2)) break;
          if (i && !(tas[i - 1].compareDocumentPosition(n) & 4)) continue;
          const p = n.parentElement; if (!p || !vis(p) || /^(SCRIPT|STYLE|OPTION|BUTTON)$/.test(p.tagName)) continue;
          const d = t(n.data); if (d && !isNoise(d)) before.push(d);
        }
        q = dedupChunks(before.slice(-8)).join("\n");
      }
      const cText = c ? c.innerText || "" : "";
      const near = `${cText} ${q}`; const num = (x) => +x.replace(/,/g, "");
      const mx = /최대\s*([\d,]+)\s*(자|byte|바이트)/i.exec(near) || /([\d,]+)\s*(자|byte|바이트)\s*(?:이내|이하|제한)/i.exec(near);
      const mn = /최소\s*([\d,]+)\s*(?:자|byte|바이트)/i.exec(near);
      const ctRaw = /(?:^|[^\d/.-])\d[\d,]*\s*\/\s*([\d,]+)(?![/\d])/.exec(cText);
      const ctVal = ctRaw ? num(ctRaw[1]) : 0;
      const max = +(ta.dataset?.maxlength || 0) || (mx && num(mx[1])) || (ta.maxLength > 0 && ta.maxLength < 100000 ? ta.maxLength : 0) || (ctVal >= 50 ? ctVal : 0);
      return { n: i + 1, q, req: !!(ta.required || ta.getAttribute("aria-required") === "true" || ta.classList?.contains("appRequired") || /\*/.test(`${q} ${cText}`)), min: +(ta.dataset?.minlength || 0) || (mn ? num(mn[1]) : 0), max, unit: /byte|바이트/i.test(near) ? "bytes" : "chars", space: /공백\s*(?:제외|미포함)/.test(near) ? "공백 제외" : "공백 포함",
        unlimited: max >= 5000 || !max, field: ta.name || ta.id || ta.dataset?.krId || "", kind: ta.tagName === "TEXTAREA" ? "textarea" : "rich", filled: (ta.value || ta.innerText || "").length };
    });
    return { url: location.href, title: t(document.querySelector(".recruitNoticeTitle")?.textContent) || document.title, deadline: t(document.querySelector("#deadlineTime")?.textContent), qs, raw: t(document.body.innerText).slice(0, 6000) };
  });
  const body = [`기업/공고: ${company} (${r.title})`, `지원직무: ${role}`, `접수마감: ${r.deadline}`, `수집일: ${date || new Date().toLocaleDateString("sv")}`, "",
    ...r.qs.flatMap((q) => [`${q.n}. ${q.q.replace(/^\d+[.)]\s*/, "")}`, `   - 필수 여부: ${q.req ? "필수" : "선택"}`,
      `   - 분량 제한: ${q.unlimited ? `별도 제한 표기 없음 (입력칸 최대 ${q.max || "미상"})` : `${q.min ? `최소 ${q.min} ~ ` : ""}최대 ${q.max.toLocaleString()}${q.unit === "bytes" ? "바이트" : "자"} (${q.space})`}`, ""])].join("\n");
  if (file) { await fs.writeFile(file, body, "utf8"); await fs.writeFile(file.replace(/\.txt$/, "") + ".fields.json", JSON.stringify(r, null, 1), "utf8"); }
  console.log(body);
  if (r.qs.some((q) => q.q.length < 4)) console.log("WARN 문항 문구를 못 읽은 칸이 있음 — .fields.json의 raw와 대조");
  return r;
}

/** 완성된 자소서를 화면의 문항 칸에 넣는다. 줄바꿈까지 그대로 들어갔는지 되읽고, 저장은 save를 줄 때만 (최종제출은 절대 안 함).
 *  essays(page, { file: ".../<기업>_essays.json", save: "임시저장" })
 *  map: { 1: "필드 name/id" }로 칸을 직접 지정. force: 칸에 다른 글이 있어도 바꾼다(고친 글을 다시 넣을 때). */
export async function essays(page, { file, map = {}, force = false, save = "" } = {}) {
  const qs = JSON.parse((await fs.readFile(file, "utf8")).replace(/^\uFEFF/, "")).questions || [];
  const boxes = await page.evaluate(() => {
    const vis = (e) => !!(e.offsetWidth > 0 || e.getClientRects?.().length > 0);
    let tas = [...document.querySelectorAll("textarea,[contenteditable=true]")].filter((e) => vis(e) && !e.disabled && !e.readOnly && !/recaptcha/.test(e.name || "") && !/experienceBuilder/.test(e.name || ""));
    const own = tas.filter((e) => /coverLetter|introduction|sfiAns|cover|essay/i.test(e.name || e.id || ""));
    if (own.length) tas = own;
    const sq = (s) => (s || "").replace(/[^0-9A-Za-z가-힣]/g, "");
    return tas.map((ta, i) => {
      ta.dataset.krEssay = String(i + 1);
      const lbl = ta.labels?.[0] || (ta.id && [...document.querySelectorAll("label")].find((l) => l.getAttribute("for") === ta.id));
      let near = lbl ? lbl.textContent : "";
      for (let c = ta.parentElement, k = 0; c && k < 6; c = c.parentElement, k++) {
        if (c.querySelectorAll("textarea,[contenteditable=true]").length > 1) break;
        near += " " + (c.textContent || "");
      }
      return { i: i + 1, key: ta.name || ta.id || "", near: sq(near).slice(0, 6000) };
    });
  });
  // a question goes to the box that shows its wording; position only decides when the page shows no wording at all
  const sq = (s) => String(s ?? "").replace(/^\s*\d+[.)]\s*/, "").replace(/[^0-9A-Za-z가-힣]/g, "");
  const score = (q, b) => {
    const h = sq(q.header); if (h.length < 3) return 0;
    if (h.length < 6) return b.near.includes(h) ? 1 : 0;
    let hit = 0, all = 0;
    for (let i = 0; i + 6 <= h.length; i += 3) { all++; if (b.near.includes(h.slice(i, i + 6))) hit++; }
    return hit / all;
  };
  const used = new Set(), out = [];
  for (const [idx, q] of qs.entries()) {
    const want = map[q.q_num];
    const free = boxes.filter((b) => !used.has(b.i));
    let b = want ? boxes.find((x) => x.key === want || x.key === String(want).replace(/^#/, "")) : null;
    if (!b && !want) {
      const best = free.map((x) => [score(q, x), x]).sort((x, y) => y[0] - x[0]);
      if (best[0]?.[0] >= 0.5 && !(best[1]?.[0] === best[0][0])) b = best[0][1];
      else if (boxes.length === qs.length && boxes.every((x) => qs.every((y) => score(y, x) < 0.5))) b = boxes[idx];
    }
    if (!b) { out.push({ q: q.q_num, ok: false, why: "문항 칸을 못 찾음" }); continue; }
    used.add(b.i);
    const text = (q.paste || q.formatted_text || (q.paragraphs || []).map((p) => String(p).trim()).filter(Boolean).join("\n\n")).replace(/\r\n/g, "\n");
    if (!text.trim()) { out.push({ q: q.q_num, ok: false, why: "넣을 글이 비어 있음" }); continue; }
    const sel = `[data-kr-essay="${b.i}"]`;
    const read = () => page.evaluate((s) => {
      const e = document.querySelector(s), rich = e.tagName !== "TEXTAREA";
      const v = (rich ? e.innerText : e.value || "").replace(/\r\n/g, "\n").replace(/\u00a0/g, " ");
      const textOutside = (node, skip) => {
        if (!node || node === skip) return "";
        if (node.nodeType === 3) return node.data || node.textContent || "";
        let out = "";
        for (const c of node.childNodes || []) out += " " + textOutside(c, skip);
        return out;
      };
      const ctRe = /(?:^|[^\d/.-])([\d,]+)\s*(?:자|byte|바이트)?\s*\/\s*(?:최대\s*)?([\d,]+)(?![/\d])/i;
      let num = null;
      for (let box = e.parentElement, k = 0; box && k < 5; box = box.parentElement, k++) {
        if (k > 0 && box.querySelectorAll("textarea,[contenteditable=true]").length > 1) break;
        const m = textOutside(box, e).match(ctRe);
        if (m && +m[2].replace(/,/g, "") >= 50) { num = m; break; }
      }
      return { v, rich, max: e.maxLength > 0 && e.maxLength < 100000 ? e.maxLength : 0, counter: num ? num[0].replace(/^[^\d]+/, "").replace(/\s+/g, "") : "", over: num ? +num[1].replace(/,/g, "") > +num[2].replace(/,/g, "") : false };
    }, sel);
    const norm = (v, rich) => (rich ? v.replace(/\n{2,}/g, "\n\n").trim() : v);
    const before = await read();
    if (norm(before.v, before.rich) === norm(text, before.rich)) { out.push({ q: q.q_num, ok: true, same: true, len: text.length, counter: before.counter }); continue; }
    if (before.v.trim() && !force) { out.push({ q: q.q_num, ok: false, why: `칸에 다른 글 ${before.v.length}자가 있음 — 바꾸려면 force: true` }); continue; }
    if (before.max && text.length > before.max) { out.push({ q: q.q_num, ok: false, why: `${text.length}자인데 칸은 ${before.max}자까지` }); continue; }
    let after = before;
    for (const how of ["paste", "fill"]) {
      try {
        await page.evaluate((s) => document.querySelector(s).scrollIntoView({ block: "center", behavior: "instant" }), sel);
        await page.click(sel);
        if (how === "paste") { await page.keyboard.press("Control+a"); await page.keyboard.press("Backspace"); await page.keyboard.paste(text); }
        else await page.fill(sel, text);
        await page.evaluate((s) => {
          const e = document.querySelector(s);
          for (const ev of ["input", "keyup", "change", "blur"]) e.dispatchEvent(new Event(ev, { bubbles: true }));
          if (window.$?.fn) window.$(e).trigger("input").trigger("keyup").trigger("change");
          e.setSelectionRange?.(0, 0); e.scrollTop = 0; e.blur();
        }, sel);
        await page.waitForTimeout(300);
        after = await read();
      } catch (err) { after = { ...before, err: one(err.message).slice(0, 80) }; }
      if (norm(after.v, after.rich) === norm(text, after.rich)) break;
    }
    const ok = norm(after.v, after.rich) === norm(text, after.rich) && !after.over;
    out.push({ q: q.q_num, ok, len: text.length, paras: text.split("\n\n").length, counter: after.counter,
      why: ok ? "" : after.over ? `사이트가 세는 글자 수 초과 (${after.counter})` : after.err || `들어간 글이 원문과 다름 (${after.v.length}/${text.length}자)` });
  }
  for (const r of out) console.log(`Q${r.q}: ${r.ok ? (r.same ? "이미 같은 글" : "OK 줄바꿈까지 일치") : "확인 필요 — " + r.why}${r.len ? ` · ${r.len}자` : ""}${r.paras ? ` · ${r.paras}문단` : ""}${r.counter ? ` · 화면 ${r.counter}` : ""}`);
  const ok = out.length > 0 && out.every((r) => r.ok);
  if (save && ok) return { ok, out, saved: await press(page, save) };
  if (save) console.log(`저장 안 함: 확인이 필요한 문항이 있음`);
  return { ok, out };
}

// ---- Midas IT (*.recruiter.co.kr) preset: builds ops from the profile for whatever step is on screen ----
export async function midasOps(page, P) {
  const names = new Set(await page.evaluate(() => [...document.querySelectorAll("[name],[data-type]")].flatMap((e) => [e.name, e.dataset.type && `@${e.dataset.type}`]).filter(Boolean)));
  const has = (n) => names.has(n), o = [];
  const T = (f, v, x = {}) => o.push({ t: "text", f, v, ...x }), D = (f, v, x = {}) => v && o.push({ t: "text", f, v, date: true, ...x });
  const R = (f, v, x = {}) => o.push({ t: "radio", f, v, ...x }), S = (f, v, x = {}) => o.push({ t: "select", f, v, ...x });
  const Q = (type, v, rel, x = {}) => o.push({ t: "search", f: `input[type="search"][data-type="${type}"]${rel ? `[data-rel-target="${rel}"]` : ""}`, v, ...x });
  const rows = (kind, key, list, each) => { if (!has(`${kind}[0].${key}`)) return; list.forEach((it, i) => { if (i) o.push({ t: "row", base: `${kind}[${i - 1}].${key}`, next: `${kind}[${i}].${key}` }); each(`${kind}[${i}]`, it); }); };
  const opt = { opt: true };
  if (has("englishName")) { T("englishName", P.basic.eng); D("birthday", P.basic.birth); R("genderFlag", P.basic.gender); }
  if (P.military.handicap && has("handicap.handicapYn")) R("handicap.handicapYn", P.military.handicap);
  if (P.military.patriot && has("patriot.patriotYn")) R("patriot.patriotYn", P.military.patriot);
  if (P.military.type && has("military.militaryTypeCode")) {
    const m = P.military; R("military.militaryTypeCode", m.type); S("military.militaryBranchCode", m.branch); S("military.militaryPositionCode", m.rank);
    D("military.militaryStartDate", m.start); D("military.militaryEndDate", m.end); S("military.militaryDischargeCode", m.discharge); T("military.militaryRole", m.role, opt);
  }
  if (P.highschool.name && has("highschool.graduationTypeCode")) {
    const h = P.highschool; R("highschool.graduationTypeCode", h.status); o.push({ t: "wait", v: 250 }); Q("highschool", h.name, "", { done: '[name="highschool.highschoolName"]' });
    S("highschool.locationCode", h.region); S("highschool.highschoolCategoryCode", h.track, opt); R("highschool.dayOrNight", h.day); D("highschool.entranceDate", h.start); D("highschool.graduationDate", h.end);
  }
  if (P.university.name && has("college[0].degreeTypeCode")) {
    const u = P.university, c = "college[0]", j = `${c}.collegeMajor[0]`; R(`${c}.degreeTypeCode`, u.degree); o.push({ t: "wait", v: 300 }); Q("college", u.name, c, { done: `[name="${c}.collegeName"]` });
    S(`${c}.locationCode`, u.region); R(`${c}.headOrBranch`, u.campus, opt); D(`${c}.entranceDate`, u.start); D(`${c}.graduationDate`, u.end); R(`${c}.entranceTypeCode`, u.entrance); R(`${c}.graduationTypeCode`, u.status);
    S(`${c}.collegeCategoryCode`, u.category); Q("major", u.major, c, { done: `[name="${j}.majorName"]` }); o.push({ t: "wait", v: 300 }); R(`${j}.majorTypeCode`, u.majorType); S(`${j}.majorCategoryCode`, u.majorCategory); R(`${j}.dayOrNight`, u.day);
    T(`${c}.score`, u.gpa); S(`${c}.perfectScore`, u.gpaMax);
  }
  rows("career", "careerCriteriaCodeSn", P.careers, (p, c) => {
    S(`${p}.careerCriteriaCodeSn`, c.type); o.push({ t: "wait", v: 200 }); T(`${p}.company`, c.company); R(`${p}.workingStatusCode`, c.working ? ["WORK", "재직중"] : ["LEAVE", "퇴사"]); o.push({ t: "wait", v: 150 });
    D(`${p}.entranceDate`, c.start); if (!c.working) D(`${p}.leavingDate`, c.end); T(`${p}.department`, c.dept); T(`${p}.position`, c.position); T(`${p}.assignedTask`, c.task); T(`${p}.salary`, c.salary, opt); T(`${p}.retirementReason`, c.reason, opt);
  });
  if (has("experienceBuilder.textInput")) T("experienceBuilder.textInput", P.careerMerged);
  if (P.license.name && has("@license")) { Q("license", P.license.name, "", { done: '[name="license[0].licenseName"]' }); o.push({ t: "wait", v: 300 }); T("license[0].organization", P.license.org); D("license[0].acquireDate", P.license.date); }
  rows("education", "educationName", P.educations, (p, e) => { T(`${p}.educationName`, e.name); o.push({ t: "wait", v: 200 }); T(`${p}.organization`, e.org); D(`${p}.startDate`, e.start); D(`${p}.endDate`, e.end); T(`${p}.time`, e.hours, { zeroIfRequired: true }); T(`${p}.comment`, e.detail); });
  rows("award", "awardName", P.awards, (p, a) => { T(`${p}.awardName`, a.name); o.push({ t: "wait", v: 200 }); T(`${p}.organization`, a.org); D(`${p}.awardDate`, a.date); T(`${p}.comment`, a.detail); });
  if (P.activity.type && has("activity[0].activityCategorySn")) {
    const a = P.activity, p = "activity[0]"; S(`${p}.activityCategorySn`, a.type); o.push({ t: "wait", v: 200 }); const org = has(`${p}.organization`);
    if (org) { T(`${p}.organization`, a.org, opt); D(`${p}.startDate`, a.start, opt); D(`${p}.endDate`, a.end, opt); T(`${p}.comment`, a.detail, opt); }
    T(`${p}.role`, org ? a.role : `${a.org} ${a.role}`);
  }
  if (P.language.name && has("@foreignExam")) Q("foreignExam", P.language.name, "", { done: '[name="languageExam[0].languageExamName"]' }); // last: opens the YBM popup
  if (P.language.name && has("@foreignExam")) { T("languageExam[0].score", P.language.score, opt); T("languageExam[0].perfectScore", P.language.max, opt); }
  return o;
}

/** One call per Midas step: fill → required check → save. Set go:false to only fill and inspect. */
export async function midasStep(page, P, { go = true, extra = [] } = {}) {
  const res = await fill(page, [...(await midasOps(page, P)), ...extra]);
  const miss = await missing(page);
  if (!go) return { miss };
  if (res.some((x) => /foreignExam/.test(x.f) && x.r === "OK")) { // just picked: the vendor popup must finish before leaving this step
    const r = await press(page, "임시저장");
    console.log("YBM 팝업 확인 → 점수 인증이 끝나면 midasStep을 다시 호출(입력된 칸은 건너뜀)");
    return { miss, saved: r.ok, ybm: true };
  }
  // 숨은 필수칸(면허 등록번호)만 남았으면: 임시저장 → 새로고침으로 서버가 비활성화하게 한다
  const hidden = miss.filter((m) => m.endsWith("(숨김)")), real = miss.filter((m) => !m.endsWith("(숨김)"));
  // a school/exam the search did not find is not always marked required — never walk past it
  const unfound = res.filter((x) => /정확히 일치하는 결과 없음/.test(x.r)).map((x) => x.f);
  if (unfound.length) { const r = await press(page, "임시저장"); return { miss: [...miss, ...unfound], saved: r.ok, moved: false }; }
  if (real.length) { const r = await press(page, "임시저장"); return { miss, saved: r.ok }; }
  if (hidden.length) { const r = await press(page, "임시저장"); if (!r.ok) return { miss, saved: false }; await page.reload(); await page.waitForLoadState("load"); }
  const r = await press(page, "다음");
  return { miss, saved: r.ok, moved: r.moved };
}
