// ฟอร์มข้อมูลเลนส์ ใช้ทั้งหน้าสแกนและหน้าฐานข้อมูล
import { el, icon } from "./common.js";

export const MAIN = [
  ["model", "ชื่อรุ่น"], ["brand", "แบรนด์"], ["eye", "ข้าง (R/L)"], ["sph", "SPH"], ["add", "ADD"], ["dia", "DIA (mm)"],
  ["index", "INDEX"], ["corridor", "CORRIDOR"], ["type", "ชนิดเลนส์"], ["coating", "โค้ทติ้ง"], ["color", "สี"], ["qty", "จำนวน"],
];
const MORE = [["cyl", "CYL"], ["axis", "AXIS"], ["bc", "BC"], ["lot", "LOT"], ["barcode", "บาร์โค้ด"], ["fda", "เลข อย."], ["maker", "ผู้จำหน่าย"], ["note", "หมายเหตุ"]];
export const NAMES = Object.fromEntries([...MAIN, ...MORE]);
const GROUPS = [["เลนส์", ["model", "brand"]], ["ค่าสายตา", ["sph", "add", "eye", "dia"]], ["รายละเอียด", ["index", "corridor", "type", "coating", "color", "qty"]]];
const WIDE = new Set(["type", "coating", "color", "qty", "note"]);

// ต้องตรงกับ SAME ใน server/store.py: ตรงกันทุกช่องนี้ = เลนส์แบบเดียวกัน
const SAME = [...MAIN.map(m => m[0]).filter(k => k !== "qty"), "cyl", "axis", "bc"];
const keyOf = r => SAME.map(k => String(r[k] || "").replace(/\s/g, "").toUpperCase()).join("|");
export const findSame = (rows, values) => rows.find(r => keyOf(r) === keyOf(values));

export class LensForm {
  constructor(box, fields, { onChange = () => {}, suggest = {}, warnFirst = false } = {}) {
    this.onChange = onChange; this.items = {}; this.ready = false;
    const first = warnFirst ? Object.keys(NAMES).filter(k => fields[k]?.ok === false) : [], rest = keys => keys.filter(k => !first.includes(k));   // ช่องที่ต้องดูอยู่บนสุด
    const tile = key => this.tile(key, NAMES[key], fields[key], suggest[key]);
    const more = el("details", { className: "more" }, el("summary", { textContent: "ข้อมูลเพิ่มเติม" }), el("div", { className: "tiles" }, ...rest(MORE.map(m => m[0])).map(tile)));
    box.replaceChildren(...[...(first.length ? [["ควรดู เทียบกับภาพจากซอง", first]] : []), ...GROUPS.map(([n, keys]) => [n, rest(keys)])].filter(g => g[1].length).map(([name, keys]) => el("fieldset", {}, el("legend", { textContent: name }), el("div", { className: "tiles" }, ...keys.map(tile)))), more);
    more.open = ["cyl", "axis", "bc"].some(k => this.items[k].input.value);
    this.more = more; this.ready = true; this.onChange();
  }

  tile(key, name, field = {}, suggest) {
    const value = field.value || (key === "qty" ? "1" : "");
    const input = el("input", { id: `f_${key}`, value, autocomplete: "off", placeholder: "ไม่มี" });
    const item = this.items[key] = { key, input, first: value, field, error: "", mark: el("span", { className: "mark" }), help: el("div", { className: "help" }) };
    input.oninput = () => { item.error = ""; this.paint(item); };
    let control = input, label = el("label", { htmlFor: input.id, textContent: name });
    if (key === "eye") {
      input.type = "hidden"; label = el("span", { textContent: name });
      item.buttons = ["R", "L"].map(v => el("button", { type: "button", textContent: v, onclick: () => this.set(key, input.value === v ? "" : v) }));
      control = el("div", { className: "pick", role: "group", ariaLabel: name }, ...item.buttons, input);
    }
    if (key === "qty") {
      input.inputMode = "numeric";
      const step = (n, t, aria) => el("button", { type: "button", textContent: t, ariaLabel: aria, onclick: () => this.set(key, String(Math.max(1, (parseInt(input.value) || 1) + n))) });
      control = el("div", { className: "pick" }, step(-1, "−", "ลดจำนวน"), input, step(1, "+", "เพิ่มจำนวน"));
    }
    if (suggest?.length) {
      const list = el("datalist", { id: `l_${key}` }, ...suggest.map(v => el("option", { value: v })));
      input.setAttribute("list", list.id); label.append(list);
    }
    item.box = el("div", { className: `tile${WIDE.has(key) || (key === "eye" && field.spot) ? " wide" : ""}` }, el("div", { className: "head" }, label, item.mark), ...(field.spot ? [el("img", { className: "spot", src: field.spot, alt: `ภาพจากซอง ช่อง ${name}` })] : []), control, item.help);
    this.paint(item);
    return item.box;
  }

  set(key, value) { this.items[key].input.value = value; this.items[key].input.oninput(); }

  // ok = AI อ่านตรงกับรูป, edited = ผู้ใช้แก้แล้ว, warn = AI ไม่แน่ใจ, error = บันทึกไม่ได้
  state(key) {
    const i = this.items[key];
    if (i.error) return "error";
    if (i.input.value !== i.first) return "edited";
    return i.field.ok === false ? "warn" : i.field.ok && i.first ? "ok" : "";
  }

  paint(item) {
    const state = this.state(item.key), f = item.field;
    item.box.dataset.state = state;
    item.mark.replaceChildren(...(state === "ok" || (state === "edited" && item.input.value) ? [icon("ok", state === "edited" ? "แก้ไขแล้ว" : "ตรงกับรูป")] : state === "warn" || state === "error" ? [icon("warn", "ควรตรวจ")] : []), ...(f.ai && (state === "ok" || state === "warn") ? [el("span", { className: "ai", textContent: "Claude" })] : f.known && (state === "ok" || state === "warn") ? [el("span", { className: "ai", textContent: "จำได้", title: "ใช้ข้อมูลจากซองที่เคยบันทึกหรือคลังแบรนด์" })] : []));
    item.buttons?.forEach(b => b.setAttribute("aria-pressed", String(b.textContent === item.input.value)));
    const other = state === "warn" ? (f.options || []).filter(o => o !== item.input.value) : [];
    item.help.replaceChildren(...(state === "error" ? [item.error] : state === "warn" ? [f.why?.[0] || "ควรตรวจ", ...other.map(o => el("button", { type: "button", className: "chip", textContent: `เปลี่ยนเป็น ${o}`, onclick: () => this.set(item.key, o) }))] : []));
    if (this.ready) this.onChange();
  }

  count(state) { return Object.keys(this.items).filter(k => this.state(k) === state).length; }
  unsure() { return Object.keys(this.items).filter(k => this.state(k) === "warn"); }
  values() { return Object.fromEntries(Object.values(this.items).map(i => [i.key, i.input.value.trim()])); }

  errors(bad = {}) {
    let first;
    for (const key in bad) if (this.items[key]) { this.items[key].error = bad[key]; this.paint(this.items[key]); first ??= this.items[key]; }
    if (!first) return;
    if (this.more.contains(first.box)) this.more.open = true;
    first.box.scrollIntoView({ block: "center" }); first.input.focus({ preventScroll: true });
  }
}
