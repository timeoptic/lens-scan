"""ทดสอบครบวงจร: สแกน -> ยืนยัน -> Excel, ไฟล์ถูกล็อก, แก้, ลบ, แถวที่ผู้ใช้แก้เองต้องอยู่"""
import os, sys, tempfile, ctypes, json
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R + "/server")
os.environ["LENS_AI"] = "0"; os.environ["LENS_DATA"] = tempfile.mkdtemp()
import app as A
from openpyxl import load_workbook
c = A.app.test_client(); H = {"X-Lens": "1"}; D = R + "/tests/img/"; B = "http://localhost"
def scan(n): return c.post("/api/scan", data={"photo": open(D + n, "rb")}, headers=H, base_url=B).get_json()
def sheet(): w = load_workbook(A.store.xlsx)["ข้อมูลเลนส์"]; return w, {x.value: x.column for x in w[1]}
def save(d, **o): return c.post("/api/save", json=dict(draft=d["draft"], values={**{k: f["value"] for k, f in d["fields"].items()}, **o}), headers=H, base_url=B)
d = scan("L00_colon_1.jpg"); assert d["clear"]
r = save(d, sph="1.5O.0"); assert r.status_code == 422 and "sph" in r.get_json()["bad"]
r = save(d, note="=1+1").get_json(); assert r["id"] == 1 and not r["message"], r
assert save(d).status_code == 410
w, k = sheet(); g = lambda n, r=2: w.cell(r, k[n]).value
assert (g("SPH"), g("ADD"), g("DIA (mm)"), g("จำนวน")) == (-1.5, 3.0, "70/28", 1); assert w.cell(2, k["SPH"]).number_format == "+0.00;-0.00;0.00"; assert w.cell(2, k["หมายเหตุ"]).data_type == "s"
w.cell(1, 30, "ราคา"); w.cell(2, 30, 990); w.parent.save(A.store.xlsx)   # ผู้ใช้เพิ่มคอลัมน์เอง
r = save(scan("L00_colon_1.jpg")).get_json(); assert r["merged"] and r["qty"] == 2, r; w, k = sheet(); assert g("จำนวน") == 2 and w.max_row == 2 and g("ราคา") == 990
# ล็อกไฟล์เหมือนเปิดใน Excel
K = ctypes.windll.kernel32; K.CreateFileW.restype = ctypes.c_void_p; h = K.CreateFileW(A.store.xlsx, 0xC0000000, 1, None, 3, 0, None)
r = save(scan("L00_colon_1.jpg"), model="A2").get_json(); assert "เปิดอยู่" in r["message"], r
assert A.store.pending() == 1; K.CloseHandle(ctypes.c_void_p(h)); assert A.store.sync() and A.store.pending() == 0
w, k = sheet(); assert g("ราคา") == 990 and g("ชื่อรุ่น", 3) == "A2"
v = {x: y for x, y in A.store.rows()[0].items() if isinstance(y, str)}
assert c.put("/api/rows/2", json=dict(values={**v, "sph": "-2.25"}), headers=H, base_url=B).status_code == 200; w, k = sheet(); assert g("SPH", 3) == -2.25
c.delete("/api/rows/1", headers=H, base_url=B); w, k = sheet(); assert g("เลขที่", 2) == 2 and w.max_row == 2 and w.cell(2, k["รูปภาพ"]).hyperlink.target == "photos/2.jpg"
assert c.post(f"/api/undo/{r['move']}", headers=H, base_url=B).status_code == 200 and not A.store.rows()
assert c.post("/api/scan", data={"photo": (__import__("io").BytesIO(b"xx"), "a.jpg")}, headers=H, base_url=B).status_code == 400
ph = {"environ_base": {"REMOTE_ADDR": "192.168.50.9"}, "base_url": "http://192.168.50.21:8095"}
assert c.get("/api/rows", **ph).status_code == 403 and c.get("/?k=" + A.KEY, **ph).status_code == 200 and c.get("/api/phone", **ph).status_code == 403
assert c.delete("/api/rows/2", base_url=B).status_code == 403
print("APP OK")
