"""ซองจริง: อ่านหน้า+หลัง รวมเป็นรายการเดียว แล้วลง Excel"""
import os, sys, tempfile
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R + "/server"); os.environ["LENS_AI"] = "0"; os.environ["LENS_DATA"] = tempfile.mkdtemp()
import app as A
from openpyxl import load_workbook
c = A.app.test_client(); H = {"X-Lens": "1"}; B = "http://localhost"
def scan(n, **k): return c.post("/api/scan", data={"photo": open(f"{R}/tests/real/{n}", "rb"), **k}, headers=H, base_url=B).get_json()
def save(d): r = c.post("/api/save", json=dict(draft=d["draft"], values={k: f["value"] for k, f in d["fields"].items()}), headers=H, base_url=B); assert r.status_code == 200, r.get_json(); return r.get_json()
def chk(d, **t):
    for k, v in t.items(): assert d["fields"][k]["value"] == v, (k, v, d["fields"][k]["value"])
T1 = dict(brand="TANTAWAN", model="K6", sph="-1.50", add="+3.00", dia="70/28", index="1.49", type="BIFOCAL ROUND TOP", coating="UC")
T2 = dict(brand="PUPIL", model="PO3", eye="L", sph="-1.25", add="+1.25", dia="70", index="1.56", type="PROGRESSIVE", corridor="12", coating="BLUE UV415 HMC", color="PHOTOCHROMIC BROWN")
W = lambda d: {k: f["why"] for k, f in d["fields"].items() if not f["ok"]}
d = scan("IMG_0182.HEIC"); chk(d, **T1); print("warn:", W(d)); assert not save(d)["merged"]
d = scan("IMG_0184.HEIC"); chk(d, **T2); print("warn:", W(d)); save(d); assert A.store.rows()[0]["warn"] == list(W(d))
print("learned:", A.store.learned())
d = scan("IMG_0182.HEIC"); chk(d, **T1); r = save(d); assert r["merged"] and r["qty"] == 2, r
for r in load_workbook(A.store.xlsx).active.iter_rows(values_only=True): print(r[:15])
print("REAL OK")
