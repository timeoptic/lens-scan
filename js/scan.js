// หน้าสแกน: ถ่ายรูป -> AI ใส่ช่องให้ -> บันทึก
import { $, api, el, icon, live, say, setupDialogs, thaiTime } from "./common.js";
import { LensForm, findSame } from "./form.js";

const touch = matchMedia("(pointer: coarse)").matches;
let queue = [], total = 0, draft = null, form = null, rows = [];

function show(name) {
  for (const id of ["start", "busy", "review"]) $(id).hidden = id !== name;
  scrollTo(0, 0);
}
const title = r => [r.brand, r.model].filter(Boolean).join(" ") || `เลขที่ ${r.id}`;

async function loadRows() {
  try {
    const d = await api("/api/rows");
    rows = d.rows;
    const latest = [...rows].sort((a, b) => b.last.localeCompare(a.last)).slice(0, 5);
    $("recentList").replaceChildren(...latest.map(r => el("li", {},
      el("div", {}, el("strong", { textContent: title(r) }), el("span", { textContent: [r.sph && `SPH ${r.sph}`, r.add && `ADD ${r.add}`, r.eye].filter(Boolean).join("  ") })),
      el("div", {}, el("strong", { textContent: `${r.qty} ชิ้น` }), el("span", { textContent: thaiTime(r.last) })))));
    $("recent").hidden = !rows.length;
  } catch (e) { say(e.error, "error"); }
}

function begin(files) {
  queue = [...files]; total = queue.length;
  if (total) { say(""); next(); }
}

async function next() {
  draft = null;
  const file = queue.shift(), text = total > 1 ? `AI กำลังอ่านรูปที่ ${total - queue.length} จาก ${total}` : "AI กำลังอ่านซอง";
  $("busyText").textContent = text; show(file ? "busy" : "start");   // ซ่อนปุ่มทันที กันกดซ้ำระหว่างโหลด
  await loadRows();
  if (file) await scan(file, text);
}

async function scan(file, text) {
  $("busyText").textContent = text; show("busy");
  const body = new FormData(); body.append("photo", file);
  try { review(await api("/api/scan", { method: "POST", form: body })); }
  catch (e) { say(e.error, "error"); draft ? show("review") : queue.length ? next() : show("start"); }   // ถ่ายใหม่ไม่สำเร็จ = เก็บรูปเดิมไว้
}

function review(data) {
  draft = data.draft; form = null;
  $("photo").src = data.image;
  $("retake").classList.toggle("unclear", !data.clear);
  $("retake").lastElementChild.textContent = touch ? (data.clear ? "แตะรูปเพื่อถ่ายใหม่" : "รูปไม่ชัด แตะเพื่อถ่ายใหม่") : (data.clear ? "คลิกรูปเพื่อเปลี่ยน" : "รูปไม่ชัด คลิกเพื่อเปลี่ยน");
  $("cancel").textContent = queue.length ? "ข้าม" : "ยกเลิก";
  const suggest = {};
  for (const k of ["model", "brand", "type", "coating", "color"]) suggest[k] = [...new Set(rows.map(r => r[k]).filter(Boolean))];
  form = new LensForm($("form"), data.fields, { suggest, warnFirst: true, onChange: () => update(data) });
  update(data);
  $("aiNote").hidden = !data.ai;
  $("aiNote").textContent = data.ai === "ok" ? "รูปนี้ให้ Claude ช่วยอ่าน ช่องที่ใช้ผลจาก Claude มีป้ายกำกับ" : `Claude ช่วยอ่านไม่ได้: ${data.ai} ใช้ผลจากเครื่องนี้แทน`;
  if ($("auto").checked && canAuto(data)) save(true); else show("review");
}

// บันทึกเองได้เมื่อรูปชัด ทุกช่องผ่าน และไม่ใช่ซองที่เพิ่งบันทึกไป (อาจถ่ายซองเดิมซ้ำ)
function canAuto(data) {
  if (!data.clear || data.seen || form.count("warn") || form.count("error")) return false;
  const same = findSame(rows, form.values());
  return !same || Date.now() - new Date(same.last.replace(" ", "T")) > 10 * 60000;
}

function update(data) {
  if (!form) return;
  const warn = form.count("warn") + form.count("error"), checked = form.count("edited"), found = form.count("ok") + form.count("edited") + warn;
  const good = found && !warn && (data.clear || checked);   // แก้แล้ว = ผ่าน แม้รูปไม่ชัด
  $("save").textContent = warn ? "ยืนยันและบันทึก" : "บันทึก";
  $("summary").className = `summary ${good ? "ok" : "warn"}`;
  $("summary").replaceChildren(icon(good ? "ok" : "warn", ""), !found ? "อ่านข้อมูลจากรูปนี้ไม่ได้ กดที่รูปเพื่อถ่ายใหม่" : warn ? `มี ${warn} ช่องที่ควรดู เทียบกับภาพแล้วกดบันทึก` : !good ? "รูปไม่ค่อยชัด ควรดูอีกครั้ง" : checked ? "ตรวจครบแล้ว บันทึกได้เลย" : "ข้อมูลตรงกับรูป");
  const v = form.values(), same = findSame(rows, v), n = parseInt(v.qty) || 1;
  $("stock").textContent = data.seen ? `รูปนี้เคยบันทึกแล้ว (เลขที่ ${data.seen}) บันทึกอีกครั้งจะนับเพิ่ม` : same ? `มีเลนส์แบบนี้แล้ว ${same.qty} ชิ้น บันทึกแล้วรวมเป็น ${Number(same.qty) + n} ชิ้น` : "เลนส์แบบใหม่ ยังไม่มีในฐานข้อมูล";
}

async function save(auto = false) {
  $("save").disabled = true;
  try {
    const values = form.values(), r = await api("/api/save", { method: "POST", json: { draft, values, confirmed: form.unsure() } });
    const text = `${auto ? "ระบบ" : ""}${r.merged ? "เพิ่มจำนวน" : "บันทึก"} ${title({ ...values, id: r.id })} แล้ว ตอนนี้มี ${r.qty} ชิ้น`;
    say(r.message ? `${text} (ยังไม่ลง Excel: ${r.message})` : text, r.message ? "" : "good", { action: "เลิกทำ", onAction: () => undo(r.move) });
    next();
  } catch (e) { show("review"); say(e.error, "error"); form.errors(e.bad); }
  $("save").disabled = false;
}
async function undo(move) {
  try { await api(`/api/undo/${move}`, { method: "POST" }); say("เลิกทำแล้ว"); await loadRows(); }
  catch (e) { say(e.error, "error"); }
}
$("save").onclick = () => save();
$("auto").checked = localStorage.getItem("auto") === "1";   // จำไว้แยกแต่ละเครื่อง เริ่มต้นปิด
$("auto").onchange = () => localStorage.setItem("auto", $("auto").checked ? "1" : "0");
$("form").onkeydown = e => { if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); e.target.blur(); } };
$("cancel").onclick = () => { say(""); next(); };

const pick = (button, input, done) => {
  $(button).onclick = () => $(input).click();
  $(input).onchange = e => { const files = [...e.target.files]; e.target.value = ""; if (files.length) done(files); };
};
pick("shoot", touch ? "cameraFile" : "albumFile", begin);
pick("album", "albumFile", begin);
if (touch) $("retakeFile").setAttribute("capture", "environment");
pick("retake", "retakeFile", files => { say(""); scan(files[0], "AI กำลังอ่านรูปใหม่"); });
if (!touch) { $("shootText").textContent = "เลือกรูปซองเลนส์"; $("shootHint").textContent = "หรือลากรูปมาวางที่นี่ เลือกได้หลายรูป"; $("album").hidden = true; }

const idle = () => !$("start").hidden;
addEventListener("dragover", e => { e.preventDefault(); if (idle()) $("shoot").classList.add("drag"); });
addEventListener("dragleave", e => { if (!e.relatedTarget) $("shoot").classList.remove("drag"); });
addEventListener("drop", e => { e.preventDefault(); $("shoot").classList.remove("drag"); if (idle()) begin(e.dataTransfer.files); });
addEventListener("beforeunload", e => { if (draft) e.preventDefault(); });

if (["localhost", "127.0.0.1"].includes(location.hostname)) {
  $("phoneBtn").hidden = false;
  $("phoneBtn").onclick = async () => { try { $("qr").src = (await api("/api/phone")).qr; $("phone").showModal(); } catch (e) { say(e.error, "error"); } };
}
if (location.search) history.replaceState(null, "", "/");
setupDialogs(); loadRows();
live(async () => { await loadRows(); form?.onChange(); }, what => what === "data" || (idle() && !draft && !$("phone").open));
