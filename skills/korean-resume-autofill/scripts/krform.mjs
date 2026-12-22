// krform.mjs — reusable Korean ATS form engine for ego-browser rounds.
// Import from a round .mjs:  import * as kr from 'file:///<SKILLS>/korean-resume-autofill/scripts/krform.mjs'
// Guarantees: never clicks a final-submit control, never overwrites a value already on the page,
// one failing field never aborts the rest, every write is read back.

const fs = await import("node:fs/promises");
export const SUBMIT_RE = /최종\s*제출|제출\s*하기|지원서\s*제출|지원\s*완료|입사\s*지원\s*하기|^\s*제출\s*$|^\s*지원\s*하기\s*$/;
const SUBMIT_MSG_RE = /최종\s*제출|제출\s*(?:하시겠|후에?는?\s*수정|하면)|지원을?\s*완료/;
const ATS_RE = /recruiter\.co\.kr|jobda\.im|greetinghr\.com|ninehire|saramin|jobkorea|careers?\.|recruit|apply/i;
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
    const vis = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
    const labelOf = (e) => {
      const l = e.labels?.[0]; if (l && t(l.textContent)) return t(l.textContent);
      const a = e.getAttribute("aria-label") || document.getElementById(e.getAttribute("aria-labelledby") || "")?.textContent; if (t(a)) return t(a);
      const cell = e.closest("td,dd"); const h = cell?.previousElementSibling; if (h && t(h.textContent)) return t(h.textContent);
      let p = e.parentElement;
      for (let i = 0; i < 4 && p && p.querySelectorAll("input,select,textarea").length <= 4; i++, p = p.parentElement) {
        const x = [...p.children].find((c) => !c.contains(e) && /^(LABEL|DT|TH|H\d|SPAN|P|STRONG)$/.test(c.tagName) && t(c.textContent) && t(c.textContent).length < 60);
        if (x) return t(x.textContent);
      }
      return "";
    };
    let n = document.documentElement.dataset.krSeq ? +document.documentElement.dataset.krSeq : 0;
    const out = [], groups = new Map(), full = [];
    for (const e of document.querySelectorAll("input,select,textarea,[contenteditable=true]")) {
      const type = e.tagName === "SELECT" ? "select" : e.tagName === "TEXTAREA" ? "textarea" : e.isContentEditable ? "rich" : e.type;
      if (type === "hidden" || /recaptcha/.test(e.name || "")) continue;
      const box = type === "radio" || type === "checkbox";
      const lab = box ? e.closest("label") || e.labels?.[0] || e.parentElement : null;
      const shown = vis(e) || (lab && vis(lab));
      if (!e.dataset.krId) e.dataset.krId = "k" + ++n;
      const d = { id: e.dataset.krId, name: e.name || e.id || "", type, req: e.required || e.getAttribute("aria-required") === "true", dis: !!e.disabled, ro: !!e.readOnly, shown,
        max: e.maxLength > 0 ? e.maxLength : +e.dataset.maxlength || 0, ph: e.placeholder || "", dates: e.dataset.dates || "", dtype: e.dataset.type || "", rel: e.dataset.relTarget || "" };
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
    document.documentElement.dataset.krSeq = n;
    for (const d of full) {
      if (!d.shown && !showAll) continue;
      const f = (d.req ? "*" : "") + (d.dis ? "x" : "") + (d.ro ? "ro" : "");
      let s = `${d.id} ${d.name || "-"} ${d.type}${f ? "(" + f + ")" : ""}`;
      if (d.dtype) s += ` <${d.dtype}>`;
      if (d.dates) s += ` ${d.dates.split(" ")[0].split(":")[1] || ""}`;
      if (d.max && d.max < 5000) s += ` max${d.max}`;
      if (d.type === "radio" || d.type === "checkbox") s += ` {${d.opts.map((o) => (o[2] ? "●" : "") + (o[0] || o[1])).join("|")}}`;
      else {
        if (d.label || d.ph) s += ` "${(d.label || d.ph).slice(0, 40)}"`;
        if (d.type === "select" && !d.dis) s += d.opts.length <= 30 ? ` {${d.opts.map((o) => o[0]).join("|").slice(0, 400)}}` : ` [${d.opts.length} opts]`;
        if (d.val) s += ` = ${t(d.val).slice(0, 40)}`;
      }
      out.push(s);
    }
    const heads = [...document.querySelectorAll("h1,h2,h3,legend")].filter(vis).map((h) => t(h.textContent)).filter(Boolean).slice(0, 25);
    const btns = [...new Set([...document.querySelectorAll("button,a.btn,input[type=button],input[type=submit]")].filter(vis).map((b) => t(b.textContent || b.value)).filter((x) => x && x.length < 16))].slice(0, 30);
    return { url: location.href, title: document.title, heads, btns, out, full };
  }, all);
  if (file) await fs.writeFile(file, JSON.stringify(r.full, null, 1), "utf8");
  if (print) console.log([`SCAN ${r.url.split("?")[0]} | ${r.heads.join(" / ")}`, `BUTTONS ${r.btns.join(" | ")}`, "(* 필수, x 비활성, ro 읽기전용, ● 선택됨)", ...r.out].join("\n"));
  return r;
}

// ---- single field operations (all run in-page or through trusted input) ----
const SEL = (f) => (/^k\d+$/.test(f) ? `[data-kr-id="${f}"]` : /[\[\]#.:> ]/.test(f) && !/^[\w.\[\]-]+$/.test(f) ? f : `[name="${f}"]`);

async function state(page, sel) {
  return page.evaluate((s) => {
    const e = document.querySelector(s); if (!e) return null;
    e.scrollIntoView({ block: "center", behavior: "instant" });
    const v = e.tagName === "SELECT" ? (e.value ? e.options[e.selectedIndex]?.text.trim() : "") : e.isContentEditable ? e.innerText : e.value;
    let kind = "";
    const dd = (e.dataset.dates || "").split(/\s+/)[0]; const [grp, k] = dd.split(":");
    if (k) {
      kind = k;
      if (!/^YMD?$/.test(k)) { const sib = [...document.querySelectorAll("[data-dates]")].map((x) => x.dataset.dates.split(/\s+/)[0].split(":")).find((x) => x[0] === grp && /^YMD?$/.test(x[1])); kind = sib ? sib[1] : ""; }
    }
    return { v: v ?? "", dis: e.disabled, ro: e.readOnly, req: e.required, tag: e.tagName, type: e.type, max: e.maxLength > 0 ? e.maxLength : 0, ph: e.placeholder || "", dateKind: kind, rich: e.isContentEditable, w: e.getBoundingClientRect().width };
  }, sel);
}

/** date value {ymd:"2024.01.31", ym:"2024.01"} -> the shape this input expects */
export function fmtDate(d, st) {
  if (typeof d === "string") d = d.split(".").length === 3 ? { ymd: d, ym: d.split(".").slice(0, 2).join(".") } : { ym: d };
  const hint = st.ph || "";
  const wantDay = st.dateKind === "YMD" || st.type === "date" || /(?:YYYY|yyyy|0000|년).{0,2}(?:MM|mm|00|월).{0,2}(?:DD|dd|00|일)/.test(hint) || st.max === 10 || st.max === 8;
  const wantMonth = st.dateKind === "YM" || st.type === "month" || (!wantDay && (/(?:YYYY|yyyy).{0,2}(?:MM|mm)/.test(hint) || st.max === 7 || st.max === 6));
  const raw = wantMonth ? d.ym : d.ymd ?? (wantDay ? null : d.ym);
  if (!raw) return null; // the form needs a day the profile does not have
  const sep = st.type === "date" || st.type === "month" || /[Yy]{4}-|0000-/.test(hint) ? "-" : /[Yy]{4}\//.test(hint) ? "/" : st.max === 8 || st.max === 6 || /^[Yy]{4}[Mm]{2}/.test(hint) ? "" : ".";
  return raw.split(".").join(sep);
}

async function fire(page, sel) {
  await page.evaluate((s) => { const e = document.querySelector(s); if (e) for (const n of ["input", "change", "blur"]) e.dispatchEvent(new Event(n, { bubbles: true })); }, sel);
}

async function doText(page, op, sel) {
  let st = await state(page, sel);
  if (!st) return op.opt ? "SKIP missing" : "FAIL missing";
  if (st.dis) return op.opt ? "SKIP disabled" : "FAIL disabled";
  if (st.ro) return op.opt ? "SKIP readonly" : "FAIL readonly (외부 인증/검색 선택 칸)";
  let v = op.v;
  if (op.date) { v = fmtDate(op.v, st); if (v === null) return `ASK 일(DD) 필요 — 소스에는 ${op.v.ym ?? op.v}만 있음`; }
  v = String(v ?? "");
  if (v === "") return op.zeroIfRequired && st.req ? doText(page, { ...op, v: "0", zeroIfRequired: false }, sel) : "SKIP no value";
  if (st.type === "number") v = v.replace(/[^\d.-]/g, "");
  let note = "";
  if (st.tag === "INPUT" && v.includes("\n")) { v = v.replace(/\s*\n\s*/g, " "); note = " (단일행 칸: 줄바꿈→공백)"; }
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
  return page.evaluate(({ f, v, opt, force }) => {
    const t = (s) => (s || "").replace(/\s+/g, "").trim();
    const byId = /^k\d+$/.test(f) ? document.querySelector(`[data-kr-id="${f}"]`) : null;
    const name = byId ? byId.name : f;
    const xs = name ? [...document.querySelectorAll('input[type="radio"],input[type="checkbox"]')].filter((e) => e.name === name) : byId ? [byId] : [];
    if (!xs.length) return opt ? "SKIP missing" : "FAIL missing";
    const want = [].concat(v).map(t);
    const lab = (e) => e.closest("label") || e.labels?.[0] || e.parentElement;
    const hit = xs.find((e) => want.includes(e.value) || want.includes(t(lab(e)?.textContent)));
    if (!hit) return `FAIL no option ${want} in ${xs.map((e) => t(lab(e)?.textContent)).join("|")}`;
    if (hit.checked) return "OK already";
    const cur = xs.find((e) => e.checked);
    if (cur && hit.type === "radio" && !force) return `KEEP 기존값 "${t(lab(cur)?.textContent)}"`;
    if (hit.disabled) return opt ? "SKIP disabled" : "FAIL disabled";
    const l = lab(hit); l.scrollIntoView({ block: "center", behavior: "instant" }); l.click();
    if (!hit.checked) hit.click();
    return hit.checked ? "OK" : "FAIL click had no effect";
  }, { f: op.f, v: op.v, opt: !!op.opt, force: !!op.force });
}

async function doSelect(page, op, sel) {
  for (let i = 0; i < 8; i++) { // dependent selects enable late
    const s = await state(page, sel); if (s && !s.dis) break;
    if (!s && op.opt && i > 1) return "SKIP missing"; await page.waitForTimeout(150);
  }
  const r = await page.evaluate(({ s, v, force }) => {
    const e = document.querySelector(s); if (!e) return "FAIL missing"; if (e.disabled) return "FAIL disabled";
    const t = (x) => (x || "").replace(/\s+/g, "").trim(); const os = [...e.options];
    let o; for (const w of [].concat(v).map((x) => t(String(x)))) { o = os.find((x) => t(x.text) === w || x.value === w) || os.find((x) => x.value && t(x.text).includes(w)); if (o) break; }
    if (!o) return `FAIL no option ${v} in ${os.map((x) => x.text.trim()).slice(0, 25).join("|")}`;
    if (e.value === o.value) return "OK already";
    if (e.value && !force) return `KEEP 기존값 "${e.options[e.selectedIndex].text.trim()}"`;
    return { value: o.value };
  }, { s: sel, v: op.v, force: !!op.force });
  if (typeof r === "string") return op.opt && /missing|disabled/.test(r) ? r.replace("FAIL", "SKIP") : r;
  await page.selectOption(sel, r.value); await fire(page, sel);
  const after = await page.evaluate((s) => document.querySelector(s)?.value, sel);
  return after === r.value ? "OK" : `FAIL readback ${after}`;
}

/** Search-and-pick widgets, incl. Midas collapsed (width 0) search inputs. */
async function doSearch(page, op) {
  const sel = op.f.includes("[") || op.f.startsWith("input") ? op.f : SEL(op.f);
  const pre = await page.evaluate(({ s, v, done }) => {
    document.activeElement?.blur?.();
    const e = document.querySelector(s); if (!e) return { r: "missing" }; if (e.disabled) return { r: "disabled" };
    const w = e.closest(".search") || e.parentElement; const t = (x) => (x || "").replace(/\s+/g, " ").trim();
    const d = done ? document.querySelector(done) : null; // text left over from a failed search is not a pick
    const picked = d?.value || (d ? "" : e.value) || t(w.querySelector("label .label, .selected, .searchValue")?.textContent);
    if (picked && t(picked).toLowerCase().includes(String(v).toLowerCase())) return { r: "already" };
    const l = w.querySelector("label") || w; l.scrollIntoView({ block: "center", behavior: "instant" });
    const b = l.getBoundingClientRect(); return { x: Math.round(b.left + b.width / 2), y: Math.round(b.top + b.height / 2) };
  }, { s: sel, v: op.v, done: op.done || "" });
  if (pre.r === "already") return "OK already";
  if (pre.r) return op.opt ? `SKIP ${pre.r}` : `FAIL ${pre.r}`;
  await page.keyboard.press("Escape").catch(() => {}); // close any datepicker layer covering the widget
  await page.mouse.click(pre.x, pre.y, { label: "open search field" });
  const wide = () => page.evaluate((s) => (document.querySelector(s)?.getBoundingClientRect().width || 0) > 0, sel);
  for (let i = 0; i < 6 && !(await wide()); i++) await page.waitForTimeout(100);
  if (await wide()) { await page.fill(sel, op.v); await page.press(sel, "Enter"); }
  else { await page.evaluate((s) => document.querySelector(s)?.focus(), sel); await page.keyboard.insertText(op.v); await page.keyboard.press("Enter"); }
  let last = "";
  for (let i = 0; i < 20; i++) {
    await page.waitForTimeout(200);
    last = await page.evaluate(({ s, v }) => {
      const t = (x) => (x || "").replace(/\s+/g, " ").trim().toLowerCase(); const e = document.querySelector(s);
      const w = e?.closest(".search") || e?.parentElement?.parentElement; const shown = (b) => b.offsetWidth > 0;
      const q = ".searchResultList button, .ui-autocomplete li, [role=listbox] [role=option]";
      let bs = [...(w?.querySelectorAll(q) || [])].filter(shown); if (!bs.length) bs = [...document.querySelectorAll(q)].filter(shown);
      const name = (b) => t(b.getAttribute("title") || b.textContent); const hit = bs.find((b) => name(b) === t(v));
      if (!hit) return bs.length ? `후보 ${bs.slice(0, 12).map(name).join("|")}` : "";
      hit.scrollIntoView({ block: "center", behavior: "instant" }); hit.click(); return "picked";
    }, { s: sel, v: op.pick || op.v });
    if (last === "picked") { await page.waitForTimeout(250); return "OK"; }
    if (last && i > 4) break;
  }
  return `FAIL 정확히 일치하는 결과 없음 ${last}`; // never auto-pick a near match (예시대학교 vs 예시대학교 대학원)
}

/** Ensure row `next` exists by clicking the add button that belongs to `base`'s section. */
async function doRow(page, op) {
  const has = () => page.evaluate((s) => !!document.querySelector(s), SEL(op.next));
  if (await has()) return "OK already";
  const counts = () => page.evaluate(() => { const c = {}; for (const e of document.querySelectorAll("[name]")) { const m = /^(\w+)\[(\d+)\]/.exec(e.name); if (m) c[m[1]] = Math.max(c[m[1]] ?? 0, +m[2] + 1); } return c; });
  const before = await counts();
  for (let k = 0; k < 2; k++) {
    const clicked = await page.evaluate(({ b, k }) => {
      const base = document.querySelector(b); if (!base) return false;
      const bs = [...document.querySelectorAll("button,a")].filter((x) => x.offsetWidth > 0 && !x.disabled && (/\bbtn-?add\b/i.test(x.className) || /^\+?\s*추가(하기)?$/.test(x.textContent.trim())) && !/college/i.test(x.className));
      const after = bs.filter((x) => base.compareDocumentPosition(x) & 4), prev = bs.filter((x) => base.compareDocumentPosition(x) & 2).reverse();
      const c = [after[0], prev[0]].filter(Boolean)[k]; if (!c) return false;
      c.scrollIntoView({ block: "center", behavior: "instant" }); c.click(); return true;
    }, { b: SEL(op.base), k });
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
    for (const e of document.querySelectorAll("input,select,textarea")) {
      if (!(e.required || e.getAttribute("aria-required") === "true") || e.disabled || e.type === "hidden" || /introduction|sfiAns/i.test(e.name)) continue;
      const v = e.offsetWidth > 0;
      if (e.type === "radio" || e.type === "checkbox") { if (![...document.querySelectorAll("input")].some((r) => r.name === e.name && r.checked)) s.add(e.name); }
      else if (!e.value && e.type !== "search") s.add((e.name || e.dataset.krId || e.type) + (v ? "" : "(숨김)"));
    }
    return [...s];
  });
  console.log(m.length ? `MISSING 필수 ${m.length}: ${m.join(", ")}` : "MISSING 없음");
  return m;
}

/** Click 임시저장/다음/저장 (or a step tab) and drive the confirm dialogs. Refuses any submit control. */
export async function press(page, text, { rounds = 10 } = {}) {
  if (SUBMIT_RE.test(text)) throw new Error("BLOCKED: 최종제출 계열 버튼은 누르지 않음");
  const head = () => page.evaluate(() => `${location.pathname}|${[...document.querySelectorAll("h1")].map((h) => h.textContent.trim()).join("/")}`);
  const h0 = await head();
  const hit = await page.evaluate((x) => {
    // buttons already on the page are never dialog buttons, even when they read "저장" or "확인"
    for (const b of document.querySelectorAll("button,a")) { delete b.dataset.krOld; if (b.offsetWidth > 0) b.dataset.krOld = "1"; }
    const bs = [...document.querySelectorAll("button,a,input[type=button]")].filter((b) => b.offsetWidth > 0 && !b.disabled && (b.textContent || b.value).trim() === x);
    const b = bs[bs.length - 1]; if (!b) return false; b.scrollIntoView({ block: "center", behavior: "instant" }); b.click(); return true;
  }, text);
  if (!hit) { console.log(`PRESS ${text}: 버튼 없음`); return { ok: false, msgs: [] }; }
  const msgs = []; let idle = 0;
  for (let i = 0; i < rounds && idle < 3; i++) {
    await page.waitForTimeout(400);
    const m = await page.evaluate((src) => {
      const re = new RegExp(src); const v = (b) => b.offsetWidth > 0 && b.offsetHeight > 0;
      const bs = [...document.querySelectorAll("button,a")].filter((b) => v(b) && !b.dataset.krOld && /^(확인|예|저장)$/.test(b.textContent.trim()));
      const b = bs[bs.length - 1]; if (!b) return null;
      const msg = (b.closest("[role=dialog],[class*=modal],[class*=layer],[class*=popup],[class*=alert],[class*=dialog]") || b.parentElement?.parentElement || b).innerText.replace(/\s+/g, " ").trim().slice(0, 160);
      if (re.test(msg)) return { stop: msg }; b.click(); return { msg };
    }, SUBMIT_MSG_RE.source).catch(() => ({ nav: true }));
    if (m?.stop) { console.log(`PRESS ${text}: STOP 제출 확인창으로 보임 — "${m.stop}"`); return { ok: false, msgs, blocked: true }; }
    if (m?.msg) { msgs.push(m.msg); idle = 0; } else idle++;
    if (!m && (await head().catch(() => h0)) !== h0) break;
  }
  await page.waitForLoadState("load").catch(() => {});
  const h1 = await head(); const txt = msgs.join(" ");
  const bad = /필수|입력해|선택해|실패|오류|만료|로그인/.test(txt);
  const ok = !bad && (h1 !== h0 || /저장(?:했|되었|완료)|완료/.test(txt));
  console.log(`PRESS ${text}: ${ok ? "OK" : "확인 필요"} ${h1 !== h0 ? `→ ${h1.split("|")[1]}` : ""} ${msgs.map((m) => `[${m}]`).join(" ")}`);
  return { ok, msgs, moved: h1 !== h0 };
}

/** 자기소개서 문항 + 분량 + 필드맵. */
export async function prompts(page, { file, company = "", role = "", date = "" } = {}) {
  const r = await page.evaluate(() => {
    const t = (s) => (s || "").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n").trim(); const vis = (e) => e.offsetWidth > 0 || e.getClientRects().length > 0;
    const tas = [...document.querySelectorAll("textarea,[contenteditable=true]")].filter((e) => !/recaptcha/.test(e.name || "") && (vis(e) || /introduction|sfiAns|cover|essay/i.test(e.name || "")) && !/experienceBuilder/.test(e.name || ""));
    const LIM = /(?:최소|최대)?\s*[\d,]+\s*(?:자|byte|바이트)|\b\d+\s*\/\s*[\d,]+/i;
    const qs = tas.map((ta, i) => {
      // text between the previous answer box and this one = this question
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const before = []; let n;
      while ((n = w.nextNode())) {
        if (!(ta.compareDocumentPosition(n) & 2)) break;
        if (i && !(tas[i - 1].compareDocumentPosition(n) & 4)) continue;
        const p = n.parentElement; if (!p || !vis(p) || /^(SCRIPT|STYLE|OPTION|BUTTON)$/.test(p.tagName) || !n.data.trim()) continue; before.push(n.data.trim());
      }
      const lines = before.filter((x) => !/^\d[\d,]*\s*(?:\/\s*[\d,]+)?\s*(?:자|byte)?$/i.test(x));
      const long = lines.filter((x) => x.length > 12 && !/^\(?\s*(?:최소|최대)/.test(x));
      const q = (long.slice(i ? 0 : -1).join(" ") || lines[lines.length - 1] || "").trim();
      let c = ta.parentElement; for (let k = 0; k < 4 && c && c.querySelectorAll("textarea").length <= 1 && !LIM.test(c.innerText); k++) c = c.parentElement;
      const near = (c && c.querySelectorAll("textarea").length <= 1 ? c.innerText : "") + " " + before.join(" "); const num = (x) => +x.replace(/,/g, "");
      const mx = /최대\s*([\d,]+)\s*(자|byte|바이트)/i.exec(near), mn = /최소\s*([\d,]+)\s*(?:자|byte|바이트)/i.exec(near), ct = /\d[\d,]*\s*\/\s*([\d,]+)/.exec(near);
      const max = +(ta.dataset.maxlength || 0) || (mx && num(mx[1])) || (ct && num(ct[1])) || (ta.maxLength > 0 ? ta.maxLength : 0);
      return { n: i + 1, q, req: ta.required || /\*\s*$/.test(before.join(" ")), min: +(ta.dataset.minlength || 0) || (mn ? num(mn[1]) : 0), max, unit: /byte|바이트/i.test(near) ? "bytes" : "chars", space: /공백\s*(?:제외|미포함)/.test(near) ? "공백 제외" : "공백 포함",
        unlimited: max >= 5000 || !max, field: ta.name || ta.id || ta.dataset.krId || "", kind: ta.tagName === "TEXTAREA" ? "textarea" : "rich", filled: (ta.value || ta.innerText || "").length };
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
