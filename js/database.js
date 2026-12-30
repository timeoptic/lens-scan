// หน้าฐานข้อมูล: ดู ค้นหา แก้ ลบ และตรวจเทียบกับ Excel
import { $, api, el, icon, live, say, setupDialogs, thaiTime } from "./common.js";
import { LensForm, MAIN } from "./form.js";

const NUMERIC = new Set(["sph", "add", "dia", "index", "corridor", "qty"]), LONG = new Set(["model", "type", "coating", "color"]);
const picked = new Set();
let shown = [], onlyWarn = false, rows = [], form = null, editing = null;

async function load() {
  try {
    const d = await api("/api/rows");
    rows = d.rows;
    const ids = new Set(rows.map(r => r.id));
    picked.forEach(i => { if (!ids.has(i)) picked.delete(i); });
    $("files").hidden = !d.file;
    if (d.file) { $("xlsxPath").textContent = d.file; $("dbPath").textContent = d.db; }
    const chosen = $("brand").value, brands = [...new Set(rows.map(r => r.brand).filter(Boolean))].sort();
    $("brand").replaceChildren(el("option", { value: "", textContent: "ทุกแบรนด์" }), ...brands.map(b => el("option", { value: b, textContent: b })));
    $("brand").value = brands.includes(chosen) ? chosen : "";
    const n = rows.filter(r => r.warn.length).length;
    if (!n) onlyWarn = false;
    $("onlyWarn").hidden = !n; $("onlyWarn").textContent = `ควรตรวจ ${n}`; $("onlyWarn").setAttribute("aria-pressed", String(onlyWarn));
    draw();
  } catch (e) { say(e.error, "error"); }
}

function draw() {
  const q = $("search").value.trim().toLowerCase(), brand = $("brand").value;
  const list = rows.filter(r => (!onlyWarn || r.warn.length) && (!brand || r.brand === brand) && (!q || q.split(/\s+/).every(w => Object.values(r).join(" ").toLowerCase().includes(w))));
  shown = list; paintPicked();
  $("count").textContent = rows.length ? `แสดง ${list.length} จาก ${rows.length} รายการ รวม ${list.reduce((n, r) => n + Number(r.qty), 0)} ชิ้น` : "";
  if (!list.length) {
    $("table").replaceChildren(rows.length ? el("div", { className: "empty", textContent: "ไม่พบรายการที่ค้นหา" })
      : el("div", { className: "empty" }, "ยังไม่มีข้อมูล", el("br"), el("a", { href: "/", textContent: "เริ่มสแกนซองแรก" })));
    return;
  }
  const head = el("tr", {}, el("th", { ariaLabel: "เลือก" }), el("th", { textContent: "รูป" }), el("th", { textContent: "เลขที่" }), ...MAIN.map(([k, name]) => el("th", { className: NUMERIC.has(k) ? "num" : "", textContent: name })), el("th"));
  const cell = (label, text, className = "") => { const td = el("td", { className, textContent: text }); td.dataset.label = label; return td; };
  $("table").replaceChildren(el("table", {}, el("thead", {}, head), el("tbody", {}, ...list.map(r => el("tr", { className: picked.has(r.id) ? "picked" : "" },
    el("td", { className: "pickcell" }, el("label", {}, pickBox(r))),
    el("td", {}, el("img", { src: `/photo/${r.id}.jpg`, loading: "lazy", alt: "" })),
    cell("เลขที่", r.id),
    ...MAIN.map(([k, name]) => { const td = cell(name, r[k], NUMERIC.has(k) ? "num" : LONG.has(k) ? "wrap" : ""); if (r.warn.includes(k)) td.append(icon("warn", "AI ไม่แน่ใจตอนบันทึก")); return td; }),
    el("td", {}, el("button", { className: "btn", textContent: "แก้ไข", ariaLabel: `ดูหรือแก้ไขเลขที่ ${r.id}`, onclick: () => open(r) })))))));
}

// เลือกหลายรายการแล้วลบทีเดียว
function pickBox(r) {
  const box = el("input", { type: "checkbox", checked: picked.has(r.id), ariaLabel: `เลือกเลขที่ ${r.id}` });
  box.onchange = () => { box.checked ? picked.add(r.id) : picked.delete(r.id); box.closest("tr").classList.toggle("picked", box.checked); paintPicked(); };
  return box;
}
function paintPicked() {
  const on = shown.filter(r => picked.has(r.id)).length;
  $("bulk").hidden = !rows.length;
  $("pickAll").checked = on > 0 && on === shown.length; $("pickAll").indeterminate = on > 0 && on < shown.length; $("pickAll").disabled = !shown.length;
  $("pickAllText").textContent = shown.length < rows.length ? `เลือกทั้งหมดที่แสดง (${shown.length})` : "เลือกทั้งหมด";
  $("clearPicked").disabled = !picked.size; $("clearPicked").textContent = picked.size ? `ลบที่เลือก (${picked.size})` : "ลบที่เลือก";
}

// ป๊อปอัปยืนยัน: คืน true เมื่อกดปุ่มแดงเท่านั้น (ยกเลิก / Esc = false)
function ask(title, text, list, yes) {
  $("askTitle").textContent = title; $("askText").textContent = text; $("askYes").textContent = yes;
  $("askList").replaceChildren(...list.slice(0, 5).map(r => el("li", { textContent: [`เลขที่ ${r.id}`, r.brand, r.model, r.sph && `SPH ${r.sph}`, r.eye].filter(Boolean).join(" ") })), ...(list.length > 5 ? [el("li", { textContent: `และอีก ${list.length - 5} รายการ` })] : []));
  $("askNote").textContent = "ลบออกจากทั้งฐานข้อมูลและ Excel ระบบจะสำรองข้อมูลไว้ก่อนลบ";
  return new Promise(done => {
    let ok = false;
    $("askYes").onclick = () => { ok = true; $("ask").close(); };
    $("askNo").onclick = () => $("ask").close();
    $("ask").onclose = () => done(ok);
    $("ask").showModal();
  });
}
async function removeRows(list, title, yes) {
  const ids = list.map(r => r.id), n = list.reduce((a, r) => a + Number(r.qty), 0);
  if (!ids.length || !await ask(title, `จะลบ ${ids.length} รายการ รวม ${n} ชิ้น`, list, yes)) return;
  const buttons = [$("clearPicked"), $("clearAll")];
  buttons.forEach(b => { b.disabled = true; });
  try {
    const r = await api("/api/clear", { method: "POST", json: { ids } });
    picked.clear(); if ($("editor").open) $("editor").close();
    say(`ลบแล้ว ${r.ids.length} รายการ${r.message ? ` แต่ยังไม่ลง Excel: ${r.message}` : ""}`, r.message ? "" : "good", { action: "เลิกทำ", onAction: () => restore(r.ids) });
  } catch (e) { say(e.error, "error"); if ($("editor").open) say(e.error, "error", { where: "editorMessage" }); }
  $("clearAll").disabled = false;
  await load(); paintPicked(); check();
}
async function restore(ids) {
  try { const r = await api("/api/restore", { method: "POST", json: { ids } }); say(`กู้คืนแล้ว ${r.ids.length} รายการ${r.message ? ` แต่ยังไม่ลง Excel: ${r.message}` : ""}`, r.message ? "" : "good"); }
  catch (e) { say(e.error, "error"); }
  await load(); check();
}

async function check() {
  $("checkTitle").className = "check-title"; $("checkTitle").textContent = "กำลังตรวจข้อมูล"; $("recheck").disabled = true;
  try {
    const c = await api("/api/check"), problems = [];
    if (!c.healthy) problems.push("ไฟล์ฐานข้อมูลเสียหาย ให้ใช้ไฟล์สำรองในโฟลเดอร์ data\\backup");
    if (c.error) problems.push(c.error);
    for (const d of c.diff.slice(0, 20)) problems.push(`เลขที่ ${d.id} ช่อง ${d.field}: ฐานข้อมูล ${d.db || "ว่าง"} แต่ Excel ${d.excel || "ว่าง"}`);
    if (c.diff.length > 20) problems.push(`และอีก ${c.diff.length - 20} ช่อง`);
    if (c.missing.length) problems.push(`ยังไม่อยู่ใน Excel: เลขที่ ${c.missing.join(", ")}`);
    if (c.extra.length) problems.push(`อยู่ใน Excel แต่ไม่อยู่ในฐานข้อมูล: เลขที่ ${c.extra.join(", ")}`);
    if (c.nophoto.length) problems.push(`ไม่พบไฟล์รูป: เลขที่ ${c.nophoto.join(", ")}`);
    const ok = !problems.length;
    $("checkTitle").textContent = !ok ? `พบ ${problems.length} เรื่องที่ควรดู` : c.total ? "ฐานข้อมูลตรงกับ Excel ทุกช่อง" : "ฐานข้อมูลพร้อมใช้งาน";
    $("checkTitle").classList.add(ok ? "good" : "warn");
    $("checkText").textContent = `ฐานข้อมูล ${c.total} รายการ, Excel ${c.excel} รายการ`;
    $("problems").hidden = ok;
    const fix = [...new Set([...c.diff.map(d => d.id), ...c.missing])];
    $("problems").replaceChildren(el("ul", {}, ...problems.map(textContent => el("li", { textContent }))),
      ...(fix.length && !c.error ? [el("button", { className: "btn", textContent: "ใช้ค่าจากฐานข้อมูลเขียนลง Excel", onclick: () => rewrite(fix) })] : []));
  } catch (e) { $("checkTitle").textContent = "ตรวจไม่สำเร็จ"; say(e.error, "error"); }
  $("recheck").disabled = false;
}

async function rewrite(ids) {
  try { const r = await api("/api/rewrite", { method: "POST", json: { ids } }); r.message ? say(r.message) : say("ปรับ Excel ให้ตรงกับฐานข้อมูลแล้ว", "good"); }
  catch (e) { say(e.error, "error"); }
  check();
}

function open(row) {
  editing = row; say("", "", { where: "editorMessage" });
  $("editorTitle").textContent = `เลขที่ ${row.id} บันทึกเมื่อ ${thaiTime(row.time)}`;
  $("photo").src = `/photo/${row.id}.jpg`;
  form = new LensForm($("form"), Object.fromEntries(Object.entries(row).map(([k, value]) => [k, row.warn.includes(k) ? { value, ok: false, why: ["AI ไม่แน่ใจตอนบันทึก"] } : { value }])));
  $("editor").showModal(); $("editor").scrollTop = 0;
}

async function finish(action, done) {
  try { const r = await action(); $("editor").close(); r.message ? say(`${done} แต่ยังไม่ลง Excel: ${r.message}`) : say(done, "good"); await load(); check(); }
  catch (e) { say(e.error, "error", { where: "editorMessage" }); form.errors(e.bad); }
}
$("save").onclick = () => { finish(() => api(`/api/rows/${editing.id}`, { method: "PUT", json: { values: form.values() } }), `บันทึกเลขที่ ${editing.id} แล้ว`); };
$("remove").onclick = () => removeRows([editing], "ยืนยันลบรายการนี้?", "ลบรายการ");
$("clearPicked").onclick = () => removeRows(rows.filter(r => picked.has(r.id)), "ยืนยันลบรายการที่เลือก?", "ลบที่เลือก");
$("clearAll").onclick = () => removeRows([...rows], "ยืนยันล้างข้อมูลทั้งหมด?", "ล้างทั้งหมด");
$("pickAll").onchange = () => { shown.forEach(r => $("pickAll").checked ? picked.add(r.id) : picked.delete(r.id)); draw(); };
$("search").oninput = draw; $("brand").onchange = draw; $("recheck").onclick = check;
$("onlyWarn").onclick = () => { onlyWarn = !onlyWarn; $("onlyWarn").setAttribute("aria-pressed", String(onlyWarn)); draw(); };
setupDialogs(); load(); check();
live(async () => { await load(); await check(); }, () => !$("editor").open && !$("ask").open);   // กำลังแก้ไขอยู่ = รอให้ปิดก่อน
