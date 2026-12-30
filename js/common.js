// ส่วนที่ใช้ร่วมกันทุกหน้า
export const $ = id => document.getElementById(id);

export function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const SHAPES = { ok: "M20 6.5 9.5 17 4 11.5", warn: "M12 4 2.8 20h18.4zM12 10v4.5M12 17.2v.3" };
export function icon(name, label) {
  const span = el("span", { className: `icon ${name}`, title: label });
  span.setAttribute("role", "img"); span.setAttribute("aria-label", label);
  span.innerHTML = `<svg viewBox="0 0 24 24"><path d="${SHAPES[name]}"/></svg>`;   // ค่าคงที่ในไฟล์นี้เท่านั้น
  return span;
}

export function say(text, kind = "", { where = "message", action, onAction } = {}) {
  $(where).replaceChildren(...(text ? [el("div", { className: `note ${kind}` }, el("span", { textContent: text }), ...(action ? [el("button", { textContent: action, onclick: onAction })] : []))] : []));
}

export async function api(url, { method = "GET", json, form } = {}) {
  const headers = { "X-Lens": "1" };
  if (json) headers["Content-Type"] = "application/json";
  let response, data;
  try { response = await fetch(url, { method, headers, body: json ? JSON.stringify(json) : form }); }
  catch { throw { error: "ติดต่อโปรแกรมไม่ได้ ตรวจว่าหน้าต่าง start.bat ยังเปิดอยู่ และใช้ Wi-Fi เดียวกัน" }; }
  try { data = await response.json(); }
  catch { throw { error: `ระบบขัดข้อง (${response.status})` }; }
  if (!response.ok) throw data;
  return data;
}

// อัปเดตเองโดยไม่ต้องกดรีเฟรช: onData = ข้อมูลเปลี่ยน, idle = ตอนนี้โหลดหน้าใหม่ได้ไหม (ไม่ได้กรอกค้างอยู่)
export function live(onData, idle) {
  let seen = null, lost = false, running = false;
  async function tick() {
    if (document.hidden || running) return;
    running = true;
    try {
      const v = await api("/api/version");
      if (lost) { lost = false; say("กลับมาเชื่อมต่อแล้ว", "good"); }
      seen ??= v;
      if (v.app !== seen.app && idle()) { location.reload(); return; }
      if (v.data !== seen.data && idle("data")) { seen.data = v.data; await onData(); }
    } catch (e) { if (!lost && e.error) { lost = true; say(`${e.error} หน้านี้จะเชื่อมต่อใหม่เอง`, "error"); } }
    finally { running = false; }
  }
  setInterval(tick, 2000); document.addEventListener("visibilitychange", tick); tick();
}

export const thaiTime = t => new Date(t.replace(" ", "T")).toLocaleString("th-TH", { dateStyle: "short", timeStyle: "short" });

export function setupDialogs() {
  document.querySelectorAll("[data-close]").forEach(b => { b.onclick = () => b.closest("dialog").close(); });
  const zoom = $("zoom");
  if (!zoom) return;
  zoom.onclick = () => zoom.close();
  $("photoBtn").onclick = () => { zoom.firstElementChild.src = $("photo").src; zoom.showModal(); };
}
