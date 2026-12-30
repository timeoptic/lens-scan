import base64, hashlib, hmac, io, json, os, re, secrets, socket, sqlite3, threading, time
import cv2, qrcode
from flask import Flask, abort, jsonify, request, send_file, send_from_directory
import claude, known, ocr
from store import MAIN, MORE, Store

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # C:\\lens-scan
DATA = os.environ.get("LENS_DATA") or os.path.join(HERE, "data")
PORT = int(os.environ.get("LENS_PORT", 8095))
store = Store(DATA); app = Flask(__name__, static_folder=None); app.config["MAX_CONTENT_LENGTH"] = 40 * 2**20
_cfg = os.path.join(DATA, "key.txt")
if not os.path.exists(_cfg): open(_cfg, "w").write(secrets.token_urlsafe(9))
KEY = open(_cfg).read().strip()
drafts, dlock = {}, threading.Lock()

def local(): return request.remote_addr in ("127.0.0.1", "::1")
@app.before_request
def guard():
    host = request.host.rsplit(":", 1)[0]
    if not (host == "localhost" or re.fullmatch(r"[\d.]+", host)): abort(403)
    if request.method != "GET" and request.headers.get("X-Lens") != "1": abort(403)
    if local(): return
    k = request.args.get("k") or request.cookies.get("k") or ""
    if not hmac.compare_digest(k.encode(), KEY.encode()): return "<meta charset=utf-8><h2 style='font-family:sans-serif;padding:24px'>กรุณาสแกน QR จากหน้าเว็บบนคอมพิวเตอร์ก่อนใช้งาน</h2>", 403
@app.after_request
def hdr(r):
    if request.args.get("k") == KEY: r.set_cookie("k", KEY, max_age=86400 * 365, httponly=True, samesite="Lax")
    r.headers["X-Content-Type-Options"] = "nosniff"; r.headers["Referrer-Policy"] = "no-referrer"
    if request.path.startswith(("/css/", "/js/")): r.headers["Cache-Control"] = "no-cache"
    if request.path.startswith("/api") or request.path in ("/", "/database"): r.headers["Cache-Control"] = "no-store"
    return r
@app.errorhandler(413)
def big(e): return jsonify(error="ไฟล์รูปใหญ่เกิน 40 MB"), 413

def lan():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect(("192.168.255.255", 1)); return s.getsockname()[0]   # ไม่ได้ส่งข้อมูลจริง แค่ถามว่าใช้ IP ไหน
    except OSError: return "127.0.0.1"
    finally: s.close()

@app.get("/")
def home(): return send_from_directory(os.path.join(HERE, "html"), "index.html")
@app.get("/database")
def database(): return send_from_directory(os.path.join(HERE, "html"), "database.html")
@app.get("/<any(css,js):folder>/<path:name>")
def asset(folder, name): return send_from_directory(os.path.join(HERE, folder), name)
@app.get("/api/phone")
def phone():
    if not local(): abort(403)
    url = f"http://{lan()}:{PORT}/?k={KEY}"; b = io.BytesIO(); qrcode.make(url, box_size=7, border=2).save(b)
    return jsonify(url=url, qr="data:image/png;base64," + base64.b64encode(b.getvalue()).decode())

BOOT = secrets.token_hex(4)
def mtime(p):
    try: return os.stat(p).st_mtime_ns
    except OSError: return 0
@app.get("/api/version")
def version():
    """หน้าเว็บถามทุก 2 วินาที: app เปลี่ยน = โหลดหน้าใหม่, data เปลี่ยน = ดึงข้อมูลใหม่"""
    pages = max(mtime(e.path) for d in ("html", "css", "js") for e in os.scandir(os.path.join(HERE, d)))
    return jsonify(app=f"{BOOT}-{pages}", data=f"{mtime(store.file)}-{mtime(store.xlsx)}")

def need_eye(fields):
    """เลนส์โปรเกรสซีฟแยกข้าง R / L เสมอ: อ่านไม่เจอต้องเตือน ห้ามเว้นว่างเงียบๆ"""
    if "PROGRESSIVE" in fields.get("type", {}).get("value", "").upper() and not fields.get("eye", {}).get("value"):
        fields["eye"] = dict(value="", ok=False, why=["อ่านข้าง R / L ไม่เจอ กรุณาเลือก"], options=[])
    return fields

CORE = ("model", "brand", "sph", "dia", "index", "type")   # ทุกซองมีพิมพ์ไว้
def need_core(fields):
    """ช่องหลักที่อ่านไม่เจอเลย ต้องเตือน ห้ามเว้นว่างเงียบๆ"""
    for k in CORE:
        if not fields.get(k, {}).get("value"): fields[k] = dict(value="", ok=False, why=["อ่านจากรูปไม่เจอ กรุณาใส่เอง"], options=fields.get(k, {}).get("options", []))
    return fields

@app.post("/api/scan")
def scan():
    f = request.files.get("photo")
    if not f: return jsonify(error="ไม่พบไฟล์รูป"), 400
    raw = f.read()
    try: r = ocr.scan(raw, store.learned())
    except Exception:
        app.logger.exception("scan"); return jsonify(error="เปิดรูปนี้ไม่ได้ กรุณาถ่ายใหม่หรือใช้ไฟล์ JPG, PNG, HEIC"), 400
    view = r.pop("image"); jpg = cv2.imencode(".jpg", view, [1, 85])[1].tobytes(); d = secrets.token_hex(8)
    clear = r["sharp"] >= 25 and len(r["lines"]) >= 2 and any(r["fields"].get(k, {}).get("value") for k in ("sph", "model"))
    try: r["fields"] = known.help_read(r["fields"], r["lines"], jpg, store.history(), store.photos)
    except Exception: app.logger.exception("known")   # ความจำมีปัญหา = ใช้ผลอ่านตามเดิม
    r["fields"], ai = claude.help_read(need_core(need_eye(r["fields"])), jpg, clear)
    for f, box in r["boxes"].items():
        if f in r["fields"] and not r["fields"][f]["ok"]: r["fields"][f]["spot"] = "data:image/jpeg;base64," + base64.b64encode(ocr.spot(view, box)).decode()
    with dlock:
        for k in [k for k, v in drafts.items() if time.time() - v["t"] > 7200] + (list(drafts)[:-30] if len(drafts) > 30 else []): drafts.pop(k, None)
        drafts[d] = dict(t=time.time(), jpg=jpg, hash=hashlib.sha256(raw).hexdigest(), lines=r["lines"], fields=r["fields"])
    return jsonify(draft=d, image="data:image/jpeg;base64," + base64.b64encode(jpg).decode(), clear=clear, fields=r["fields"], ai=ai, seen=store.find_hash(hashlib.sha256(raw).hexdigest()))

EDIT = [k for k, *_ in MAIN + MORE]
LEARN = ("brand", "model", "type", "coating", "color")
def tidy(body):
    """จัดรูปแบบค่า คืน (ข้อมูล, {ช่อง: ปัญหาที่บันทึกไม่ได้}, {ช่องที่ค่าแปลก})"""
    out, bad, odd = {}, {}, set()
    for k in EDIT:
        v = re.sub(r"[\s\x00-\x1f]+", " ", str(body.get(k) or "")).strip()[:300]
        if k == "qty":
            v = v or "1"
            if not re.fullmatch(r"[1-9]\d{0,4}", v): bad[k] = "ใส่ตัวเลข 1 ขึ้นไป"
        elif k == "eye":
            v = v.upper()
            if v not in ("", "R", "L"): bad[k] = "เลือก R หรือ L"
        elif k in ocr.NUM and v:
            raw = v; v, warn = ocr.canon(k, raw)
            if warn in ("ไม่ใช่ตัวเลข", "รูปแบบไม่ปกติ"): bad[k] = warn
            elif k in ("sph", "cyl") and ocr.clean(raw)[0] not in "+-" and v != "0.00": bad[k] = "ใส่ + หรือ - นำหน้า"
            elif warn: odd.add(k)
        elif k == "coating" and v: v = ocr.coat(v)
        out[k] = v
    if not any(out[k] for k in ("model", "sph", "barcode")): bad["model"] = "ใส่ชื่อรุ่นหรือ SPH อย่างน้อย 1 อย่าง"
    return out, bad, odd

@app.post("/api/save")
def save():
    b = request.get_json()
    with dlock: d = drafts.get(b.get("draft"))
    if not d: return jsonify(error="รูปนี้บันทึกไปแล้วหรือหมดอายุ กรุณาถ่ายใหม่"), 410
    out, bad, _ = tidy(b.get("values", {}))
    if bad: return jsonify(error="มีช่องที่ต้องแก้ก่อนบันทึก", bad=bad), 422
    with dlock:
        if not drafts.pop(b["draft"], None): return jsonify(error="บันทึกไปแล้ว"), 410
    # ช่องที่ AI ไม่แน่ใจ และผู้ใช้ไม่ได้แก้หรือยืนยัน จะติดป้าย "ควรตรวจ" ไว้ในฐานข้อมูล
    sure = b.get("confirmed") or []
    warn = [k for k in EDIT if k not in sure and (k in d["fields"] and not d["fields"][k]["ok"] and out[k] == d["fields"][k]["value"])]
    try: r = store.add({**out, "text": "\n".join(d["lines"])}, d["hash"], d["jpg"], warn)
    except Exception:
        with dlock: drafts[b["draft"]] = d
        raise
    # เรียนรู้: ข้อความบรรทัดไหนบนซองคือช่องไหน
    vals = {k: ocr.plain(out[k]) for k in LEARN if out[k]}; lines = {ocr.plain(t) for t in d["lines"]}
    store.learn([(v, k) for k, v in vals.items() if len(v) > 1 and v in lines and list(vals.values()).count(v) == 1])
    return jsonify(**r, message=store.error)
@app.post("/api/undo/<int:m>")
def undo(m):
    if not store.undo(m): return jsonify(error="เลิกทำไม่ได้ รายการนี้ถูกแก้หรือลบไปแล้ว"), 409
    return jsonify(ok=True, message=store.error)
@app.get("/api/rows")
def rows(): return jsonify(rows=store.rows(), pending=store.pending(), message=store.error, local=local(), file=store.xlsx if local() else None, db=store.file if local() else None)
@app.put("/api/rows/<int:i>")
def edit(i):
    b = request.get_json(); out, bad, _ = tidy(b.get("values", {}))
    if bad: return jsonify(error="มีช่องที่ไม่ถูกต้อง", bad=bad), 422
    if not store.update(i, out): return jsonify(error="ไม่พบรายการนี้ อาจถูกลบไปแล้ว"), 404
    return jsonify(ok=True, message=store.error)
@app.delete("/api/rows/<int:i>")
def rm(i): store.delete(i); return jsonify(ok=True, message=store.error)
@app.post("/api/clear")
@app.post("/api/restore")
def clear():
    ids = (request.get_json() or {}).get("ids")
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids): return jsonify(error="ยังไม่ได้เลือกรายการ"), 400
    return jsonify(ids=store.clear(ids, int(request.path == "/api/clear")), message=store.error)
@app.get("/photo/<int:i>.jpg")
def photo(i): return send_from_directory(store.photos, f"{i}.jpg")
@app.get("/api/check")
def check(): return jsonify(store.check())
@app.post("/api/rewrite")
def rewrite():
    ids = [int(i) for i in request.get_json().get("ids", [])]; return jsonify(ok=store.rewrite(ids), message=store.error)
@app.get("/database-file")
def dbfile():
    if not local(): abort(403)
    src, tmp = store.db(), os.path.join(DATA, "download.tmp"); dst = sqlite3.connect(tmp)
    try: src.backup(dst)
    finally: src.close(); dst.close()
    b = io.BytesIO(open(tmp, "rb").read()); os.remove(tmp); return send_file(b, as_attachment=True, download_name="lens.db")
@app.get("/excel")
def excel():
    store.sync()
    if not os.path.exists(store.xlsx): return "ยังไม่มีข้อมูล", 404
    return send_file(io.BytesIO(open(store.xlsx, "rb").read()), as_attachment=True, download_name="ข้อมูลเลนส์.xlsx")

def retry():
    while True:
        time.sleep(10)
        try: store.pending() and store.sync()
        except Exception: app.logger.exception("sync")
if __name__ == "__main__":
    from waitress import serve
    # Windows ยอมให้สองโปรแกรมใช้พอร์ตเดียวกัน: เปิดซ้ำแล้วข้อมูลจะสลับกัน จึงต้องเช็กเอง
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", PORT)) == 0: print(f"\n  โปรแกรมเปิดอยู่แล้ว ใช้ได้เลยที่  http://localhost:{PORT}\n  ปิดหน้าต่างนี้ได้\n", flush=True); raise SystemExit
    threading.Thread(target=retry, daemon=True).start(); threading.Thread(target=ocr.warm, daemon=True).start()
    print(f"\n  เปิดใช้งานแล้ว:  http://localhost:{PORT}\n  ห้ามปิดหน้าต่างนี้ระหว่างใช้งาน\n", flush=True)
    serve(app, host="0.0.0.0", port=PORT, threads=8, max_request_body_size=200 * 2**20)   # เกิน 40 MB ให้ Flask ตอบเป็นข้อความไทยเอง
