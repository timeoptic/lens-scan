"""ลบหลายรายการ / ล้างทั้งหมด / กู้คืน: Excel ต้องตรง สูตรกับลิงก์ของผู้ใช้ต้องไม่เพี้ยน และมีไฟล์สำรอง"""
import glob, os, sqlite3, sys, tempfile, time
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R + "/server"); os.environ["LENS_AI"] = "0"; D = os.environ["LENS_DATA"] = tempfile.mkdtemp()
import app as A
from store import shift
from openpyxl import load_workbook
assert shift("=SUM(N2:N9)", [2, 5, 9], True) == "=SUM(N2:N6)" and shift("=N6", [2, 5], True) == "=N4" and shift("=SUM(N2:N3)", [2, 3], True) == "=SUM(#REF!)"
s = A.store; c = A.app.test_client(); H = {"X-Lens": "1"}; B = "http://localhost"
post = lambda u, ids, **k: c.post(u, json=dict(ids=ids), headers=H, base_url=B)
N = 400; real, s.sync = s.sync, lambda: True
ids = [s.add(dict(model=f"M{i}", sph="-1.00", qty=str(i)), "h", b"x")["id"] for i in range(1, N + 1)]
s.sync = real; assert s.sync()
wb = load_workbook(s.xlsx); ws = wb.active; h = {x.value: x.column for x in ws[1]}; q = ws.cell(1, h["จำนวน"]).column_letter
for r in range(2, N + 2): ws.cell(r, 30, f"={q}{r}*10"); ws.cell(r, 31, "w").hyperlink = f"http://x/{ws.cell(r, 1).value}"
wb.save(s.xlsx)
for bad in (None, [], "all", ["1"], [True]): assert post("/api/clear", bad).status_code == 400, bad
assert c.post("/api/clear", json=dict(ids=ids), base_url=B).status_code == 403 and len(s.rows()) == N
t = time.time(); r = post("/api/clear", ids[::2] + [99999]).get_json(); t = time.time() - t; assert r["ids"] == ids[::2] and not r["message"] and t < 15, (t, r["message"])
k = s.check(); assert k["total"] == k["excel"] == N // 2 and not k["diff"] and not k["extra"] and not k["missing"]
ws = load_workbook(s.xlsx).active; assert ws.max_row == N // 2 + 1
for r in range(2, ws.max_row + 1): i = ws.cell(r, 1).value; assert ws.cell(r, 30).value == f"={q}{r}*10" and ws.cell(r, 31).hyperlink.target == f"http://x/{i}" and ws.cell(r, h["รูปภาพ"]).hyperlink.target == f"photos/{i}.jpg"
assert len(post("/api/clear", ids).get_json()["ids"]) == N // 2 and not s.rows() and s.check()["excel"] == 0 and load_workbook(s.xlsx).active.max_row == 1
b = sorted(glob.glob(D + "/backup/before-clear-*.db")); assert len(b) == 2 and len(glob.glob(D + "/backup/before-clear-*.xlsx")) == 2
x = sqlite3.connect(b[0]); assert x.execute("SELECT COUNT(*) FROM lens WHERE deleted=0").fetchone()[0] == N; x.close()
assert len(post("/api/restore", ids).get_json()["ids"]) == N; k = s.check(); assert k["total"] == k["excel"] == N and not k["diff"]
s.backup = lambda: 1 / 0
try: s.clear(ids); assert 0
except ZeroDivisionError: assert len(s.rows()) == N   # สำรองไม่ได้ ห้ามลบ
print(f"CLEAR OK  ลบ {N // 2} แถวใน {t:.1f} วินาที")
