"""ฐานข้อมูล: ย้ายจากโครงสร้างเดิม, ตรวจเทียบ Excel, กฎเครื่องหมาย (ไม่ใช้ OCR จึงเร็ว)"""
import json, os, sqlite3, sys, tempfile
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R + "/server")
os.environ["LENS_AI"] = "0"; D = os.environ["LENS_DATA"] = tempfile.mkdtemp()
c = sqlite3.connect(D + "/lens.db"); c.execute("CREATE TABLE lens(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, data TEXT, hash TEXT, deleted INT DEFAULT 0, dirty INT DEFAULT 1)")
c.execute("INSERT INTO lens(id,time,data,hash) VALUES(7,'2026-12-29 10:00:00',?,'h')", (json.dumps(dict(model="OLD", sph="-1.00", qty="2")),)); c.commit(); c.close()
import app as A
from openpyxl import load_workbook
s = A.store; r = s.rows()[0]; assert (r["id"], r["model"], r["sph"], r["qty"]) == (7, "OLD", "-1.00", "2")
r0 = s.add(dict(model="K6", brand="TANTAWAN", sph="-1.50", add="+3.00", dia="70/28", index="1.49", qty="1", barcode="0012"), "x", b"x"); assert r0["id"] == 8 and not r0["merged"]
k = s.check(); assert k["healthy"] and k["total"] == k["excel"] == 2 and not k["diff"] and not k["missing"] and k["nophoto"] == [7], k
wb = load_workbook(s.xlsx); ws = wb.active; h = {c.value: c.column for c in ws[1]}; print(list(h)); ws.cell(3, h["SPH"]).value = -1.75; wb.save(s.xlsx)
k = s.check(); assert k["diff"] == [dict(id=8, field="SPH", db="-1.50", excel="-1.75")], k
assert s.rewrite([8]) and not s.check()["diff"]
# ซองเดียวกันบวกจำนวน, เลิกทำ, ต่างช่องเดียว = แถวใหม่
k6 = dict(model="k6", brand="Tantawan", sph="-1.50", add="+3.00", dia="70/28", index="1.49", qty="2")
a = s.add(k6, "y", b"x", ["sph"]); assert a["merged"] and a["id"] == 8 and a["qty"] == 3, a
assert [r["qty"] for r in s.rows() if r["id"] == 8] == ["3"] and not s.check()["diff"]
assert s.undo(a["move"]) and not s.undo(a["move"]) and [r["qty"] for r in s.rows() if r["id"] == 8] == ["1"]
z = s.add({**k6, "color": "BROWN"}, "z", b"x", ["color"]); assert not z["merged"] and s.rows()[0]["warn"] == ["color"]
assert not s.add({**k6, "sph": "+1.50"}, "z", b"x")["merged"]
assert s.undo(z["move"]) and z["id"] not in [r["id"] for r in s.rows()] and not s.check()["diff"] and not s.check()["extra"]
base = dict(model="K6", qty="1")
T = lambda **v: A.tidy({**base, **v})
assert "sph" in T(sph="1.50")[1] and not T(sph="+1.50")[1] and not T(sph="0.00")[1] and "sph" in T(sph="abc")[1] and "eye" in T(eye="X")[1]
assert T(sph="-1.30")[2] == {"sph"} and not T(sph="-1.30")[1]
s.learn([("SUPERX", "brand")]); assert s.learned() == {"SUPERX": "brand"}
import ocr
L = [("Super X", 0, 0, 300, 60), ("ZZ9", 500, 0, 600, 60), ("-2.00 -0.50", 0, 100, 200, 130), ("65mm", 300, 100, 400, 130)]
p = ocr.parse(L, {0: "brand"}); assert (p["brand"][0][0], p["model"][0][0], p["sph"][0][0], p["cyl"][0][0], p["dia"][0][0]) == ("Super X", "ZZ9", "-2.00", "-0.50", "65"), p
t = A.app.test_client(); b = {"base_url": "http://localhost"}
for u in ("/", "/database", "/css/style.css", "/js/form.js", "/api/check", "/database-file", "/excel"): assert t.get(u, **b).status_code == 200, u
for u in ("/js/../data/key.txt", "/js/%2e%2e/data/key.txt", "/data/key.txt", "/server/app.py"): assert t.get(u, **b).status_code == 404, u
# บัคที่เคยเจอ 2026-12-30
assert T(sph="−1.50")[0]["sph"] == "-1.50" and not T(sph="−1.50")[1]
u = s.add(dict(model="U", qty="1"), "h", b"x"); u2 = s.add(dict(model="U", qty="2"), "h", b"x"); s.update(u["id"], {"qty": "2"})
assert not s.undo(u2["move"]) and u["id"] in [r["id"] for r in s.rows()]   # แก้จำนวนเองแล้วเลิกทำ ห้ามลบทั้งแถว
s.add(dict(model="CTRL\x01", qty="1"), "h", b"x"); assert not s.pending() and not s.error
from store import shift
assert shift("=N4*2+$N$2", [3], True) == "=N3*2+$N$2" and shift("=SUM(N2:N5)", [5], True) == "=SUM(N2:N4)" and shift("=N3", [3], True) == "=#REF!" and shift("=N4", [3], False) == "=N4"
wb = load_workbook(s.xlsx); ws = wb.active; ws.cell(1, 30, "ลิงก์"); n = ws.max_row; ws.cell(n, 30, "web").hyperlink = "http://x/"; ws.cell(n, 31, f"=N{n}*2"); wb.save(s.xlsx)
s.delete(s.rows()[-1]["id"]); ws = load_workbook(s.xlsx).active; assert ws.cell(n - 1, 30).hyperlink and ws.cell(n - 1, h["รูปภาพ"]).hyperlink and ws.cell(n - 1, 31).value == f"=N{n - 1}*2"
wb = load_workbook(s.xlsx); wb.active.title = "X"; wb.save(s.xlsx); assert "ไม่พบชีต" in s.check()["error"]; os.rename(s.xlsx, s.xlsx + "2")   # ต้องไม่จับไฟล์ค้าง
v = lambda: t.get("/api/version", **b).get_json()
v0 = v(); assert v() == v0; s.learn([("NEWX", "model")]); assert v()["data"] != v0["data"] and v()["app"] == v0["app"]
E = lambda **k: A.need_eye({f: dict(value=x, ok=True) for f, x in k.items()}).get("eye")
assert E(type="PROGRESSIVE")["ok"] is False and E(type="PROGRESSIVE", eye="L")["ok"] and E(type="SINGLE VISION") is None and E() is None
C = lambda *t: ocr.parse([(x, 0, 40 * i, 300, 40 * i + 30) for i, x in enumerate(t)]).get("coating", [("",)])[0][0]
assert C("TANTAWAN", "Index: 1.56 HMC", "BLUE UV420 EMI", "Blue Block") == "BLUE UV420 EMI HMC" and C("BLUE UV415 HMC", "Blue Block") == "BLUE UV415 HMC"
assert C("INDEX 1.56 HMC", "Block Blue Light", "Blue Block") == "HMC" and C("Index: 1.49 UC") == "UC" and C("BLUE UV420 EMI") == "BLUE UV420 EMI"
assert C("Index: 1.60 MR-8", "ASPHERIC HMC", "BLUE UV420 SH", "DOUBLE SPIN COATING") == "BLUE UV420 SH HMC" and C("BLUE UV420 SHMC") == "BLUE UV420 SHMC"
for x in ("HMC BLUE UV420 SH", "BLUE UV420 SH HMC", "blue uv 420 sh, hmc"): assert T(coating=x)[0]["coating"] == "BLUE UV420 SH HMC", x   # เรียงแบบเดียวเสมอ ไม่งั้นแยกแถว
assert T(coating="Super Clean X")[0]["coating"] == "Super Clean X" and T(coating="BLUE UV415 HMC")[0]["coating"] == "BLUE UV415 HMC"
Y = lambda *t: ocr.parse([(x, 0, 40 * i, 300, 40 * i + 30) for i, x in enumerate(t)])["type"][0][0]
assert Y("SINGLE VISION LENS", "ASPHERIC HMC") == "SINGLE VISION ASPHERIC" and Y("SINGLE VISION LENS", "HMC") == "SINGLE VISION" and Y("BIFOCAL LENS", "Round Top") == "BIFOCAL ROUND TOP"
print("STORE OK")
