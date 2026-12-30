"""ความจำของร้าน: รู้จักรุ่นจากซองที่เคยบันทึก (ตัวหนังสือ + หน้าตาซอง) และคลังแบรนด์ใน catalog.json
ใช้เติมเฉพาะข้อมูลที่คงที่ของรุ่น  ค่าของแต่ละซอง (SPH CYL AXIS ADD DIA ข้าง) ต้องอ่านจากรูปเท่านั้น"""
import os, re, threading
from collections import Counter
import cv2, numpy as np
import ocr

FACTS = ("brand", "type", "index", "coating", "color", "corridor")
NAMES = ocr.CATALOG["names"]
MIN = 80            # จุดที่ตรงกันขั้นต่ำ (ซองคนละแบบได้ไม่เกิน ~75, ซองเดียวกันได้ 169 ขึ้นไป)
_sift, _seen, _lock = cv2.SIFT_create(1500), {}, threading.Lock()

def code(t): return ocr.plain(t or "").replace("O", "0").replace("I", "1")   # PO3 กับ P03 = รุ่นเดียวกัน
def near(a, b):
    """ต่างกันไม่เกิน 1 ตัวอักษร เช่น PUPL กับ PUPIL"""
    if a == b: return True
    if max(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1: return False
    i = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:]

def products(rows):
    """{รหัสรุ่น: แถวที่ใช้อ้างอิง}  ถ้ามีรายการที่ยังอยู่ จะไม่ใช้รายการที่ลบไปแล้ว"""
    g = {}
    for r in rows:
        if code(r["model"]): g.setdefault(code(r["model"]), []).append(r)
    return {k: [r for r in v if not r["deleted"]] or v for k, v in g.items()}

def facts(rows):
    """ค่าที่ทุกซองของรุ่นนี้ตรงกัน {ช่อง: (ค่า, จำนวนซอง)}  ถ้าเคยมีหลายค่า = ไม่ถือว่ารู้"""
    out = {}
    for f in FACTS:
        v = [r[f] for r in rows if r[f] and f not in r["warn"].split(",")] or [r[f] for r in rows if r[f]]
        if v and len({ocr.plain(x) for x in v}) == 1: out[f] = (Counter(v).most_common(1)[0][0], len(v))
    return out

# ---------- จำหน้าตาซอง ----------
def _points(gray):
    k = min(1, 900 / max(gray.shape)); return _sift.detectAndCompute(cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else gray, None)
def _photo(path):
    try: key = (path, os.path.getmtime(path))
    except OSError: return None
    if key not in _seen:
        im = cv2.imdecode(np.fromfile(path, np.uint8), 0); _seen[key] = _points(im) if im is not None else None
    return _seen[key]
def look(jpg, prods, photos):
    """เทียบกับรูปซองเดิม คืน (รหัสรุ่น หรือ None, แบรนด์ หรือ None)"""
    with _lock:
        q = _points(cv2.imdecode(np.frombuffer(jpg, np.uint8), 0)); score = {}
        if q[1] is None: return None, None
        for c, rows in prods.items():
            for r in rows[-2 if len(prods) <= 15 else -1:]:
                p = _photo(os.path.join(photos, f"{r['id']}.jpg"))
                if p is None or p[1] is None or len(p[1]) < 8: continue
                g = [m[0] for m in cv2.BFMatcher().knnMatch(q[1], p[1], k=2) if len(m) == 2 and m[0].distance < .72 * m[1].distance]
                if len(g) < MIN: continue
                _, ok = cv2.findHomography(np.float32([q[0][m.queryIdx].pt for m in g]), np.float32([p[0][m.trainIdx].pt for m in g]), cv2.RANSAC, 6)
                score[c] = max(score.get(c, 0), int(ok.sum()) if ok is not None else 0)
    top = sorted(((v, c) for c, v in score.items() if v >= MIN), reverse=True)
    if not top: return None, None
    close = [c for v, c in top if v * 1.2 > top[0][0]]
    brands = {facts(prods[c]).get("brand", ("",))[0] for c in close}
    return (close[0] if len(close) == 1 else None), (brands.pop() or None if len(brands) == 1 else None)

# ---------- ใช้ความจำกับผลที่อ่านได้ ----------
def help_read(fields, lines, jpg, rows, photos):
    out = dict(fields); prods = products(rows); texts = [ocr.plain(t) for t in lines]
    val = lambda f: (out.get(f) or {}).get("value", "")
    sure = lambda f: bool(val(f)) and out[f]["ok"]
    def put(f, v, ok, why=""):
        old = out.get(f) or {}; out[f] = dict(value=v, ok=ok, why=[] if ok else [why], known=True, read=old.get("read", []), options=list(dict.fromkeys(x for x in [v, old.get("value"), *old.get("options", [])] if x)))
    # แบรนด์จากตัวหนังสือ: ชื่อรุ่น/เทคโนโลยีที่รู้ว่าเป็นของใคร และชื่อที่อ่านตกไป 1 ตัว
    shop = {ocr.plain(r["brand"]): r["brand"] for r in rows if r["brand"] and not r["deleted"] and "brand" not in r["warn"].split(",")}
    brands = {**{ocr.plain(b): b for b in ocr.BRANDS}, **shop}
    if ocr.plain(val("brand")) not in brands:
        text = " ".join(lines).upper()
        hit = next((b for n, b in NAMES.items() if re.search(rf"(?<![A-Z]){re.escape(n)}(?![A-Z])", text)), None)
        if hit: put("brand", hit, True)
        else:
            hit = {b for k, b in brands.items() for t in ([ocr.plain(val("brand"))] if val("brand") else texts) if near(t, k)}
            if len(hit) == 1: put("brand", hit.pop(), False, "อ่านได้ใกล้เคียงชื่อนี้")
    if val("brand") and not sure("brand") and ocr.plain(val("brand")) in brands:
        name, reads = ocr.plain(val("brand")), [ocr.plain(x) for x in out["brand"].get("read", [])]
        if name in reads and all(near(x, name) for x in reads): put("brand", brands[name], True)   # มีตัวอ่านที่ได้ชื่อเต็ม ตัวอื่นตกไปแค่ 1 ตัวอักษร
        out["brand"]["options"] = [x for x in out["brand"]["options"] if ocr.plain(x) in brands]
    c = code(val("model"))
    if c in prods and not sure("model") and {code(x) for x in out["model"]["options"]} == {c}: put("model", prods[c][-1]["model"], True)
    elif c in prods and sure("model") and val("model").upper() != prods[c][-1]["model"].upper(): put("model", prods[c][-1]["model"], True)
    # หน้าตาซอง: ใช้เมื่ออ่านรุ่นหรือแบรนด์ได้ไม่ชัด
    seen = None
    if prods and not (sure("model") and sure("brand")):
        m, seen = look(jpg, prods, photos)
        if m and not sure("model"):
            name = prods[m][-1]["model"]
            if code(val("model")) == m: put("model", name, True)
            else: put("model", name, False, "หน้าซองเหมือนรุ่นนี้ แต่อ่านรหัสรุ่นไม่ชัด")
        if seen and not sure("brand"): put("brand", seen, True)
    rows = prods.get(code(val("model")), [])
    if sure("brand"): rows = [r for r in rows if not r["brand"] or ocr.plain(r["brand"]) == ocr.plain(val("brand"))]   # รหัสซ้ำกันแต่คนละแบรนด์
    if not rows: return out
    strong = sure("model") and not rows[0]["deleted"]
    for f, (v, n) in facts(rows).items():
        if not val(f):
            put(f, v, strong and f == "type", "อ่านจากรูปไม่เห็น ใช้ค่าจากซองเดิมของรุ่นนี้")
        elif ocr.plain(val(f)) == ocr.plain(v):
            if not sure(f) and strong: put(f, v, True)
        elif not sure(f):
            if strong and any(ocr.plain(v) == ocr.plain(o) for o in out[f]["options"]): put(f, v, True)
            elif v not in out[f]["options"]: out[f] = {**out[f], "options": [*out[f]["options"], v]}
        elif n >= 2 and not rows[0]["deleted"]: out[f] = {**out[f], "ok": False, "why": [f"ซองเดิมของรุ่นนี้เป็น {v}"], "options": [val(f), v]}
    return out
