"""ทดสอบการรวมผล Claude กับ OCR โดยไม่เรียก API จริง (ไม่เสียเงิน)
ส่งรูปซองจริง 3 รูปให้ Claude อ่าน (เสียเงิน):  python tests/test_claude.py --live"""
import os, sys, tempfile
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R + "/server")
os.environ["LENS_DATA"] = tempfile.mkdtemp()
import anthropic, httpx2
import app as A, claude as C, ocr
F = lambda v, ok=True, o=None: dict(value=v, ok=ok, why=[] if ok else ["ภาพไม่ชัด"], options=o or [v])
G = lambda **k: {**{f: "" for f in C.ASK}, "unsure": [], **k}

assert not C.needed(dict(model=F("K6"), sph=F("-1.50")), True) and C.needed(dict(model=F("K6"), sph=F("-1.50")), False)
assert C.needed(dict(model=F("K6")), True) and C.needed(dict(model=F("K6"), sph=F("-1.50", False)), True)
m = C.merge(dict(sph=F("-1.50"), add=F("+2.00", False), brand=F("TANTAWAN"), model=F("KG", False), dia=F("70/28", False)),
            G(sph="+1.50", add="+2.00", brand="Tantawan Co", model="K6", dia="70/28", index="1.56", axis="abc", unsure=["dia"]))
assert m["sph"]["value"] == "-1.50" and not m["sph"]["ok"] and m["sph"]["options"] == ["-1.50", "+1.50"]   # ไม่แก้ค่าเดิมเอง แค่เตือน
assert m["add"]["ok"] and m["add"]["ai"] and m["brand"] == F("TANTAWAN")
assert m["model"]["value"] == "K6" and not m["model"]["ok"] and m["model"]["options"] == ["K6", "KG"]
assert not m["dia"]["ok"] and m["index"]["value"] == "1.56" and not m["index"]["ok"] and not m["axis"]["ok"]
m = C.merge(dict(axis=F("180", False)), G(axis="abc")); assert m["axis"]["value"] == "180"   # ค่าใช้ไม่ได้ ห้ามแทนค่าเดิม
m = C.merge(dict(coating=F("BLUE UV420 SH HMC", False)), G(coating="HMC BLUE UV420 SH")); assert m["coating"]["ok"] and m["coating"]["value"] == "BLUE UV420 SH HMC"
W = lambda v, why, *read: dict(value=v, ok=False, why=[why], options=[v, *read], read=[v, *read])
m = C.merge(dict(sph=W("-3.76", "ไม่ลงตัวที่ 0.25", "-3.75"), cyl=W("-0.76", "ไม่ลงตัวที่ 0.25"), add=W("+1.50", "พบหลายค่าในรูป", "+2.00"), dia=W("70", "x", "75")), G(sph="-3.75", cyl="-0.75", add="+2.00", dia="75", unsure=["dia"]))
assert m["sph"]["value"] == "-3.75" and m["sph"]["ok"]                          # ตัวอ่าน 2 ตัวตรงกัน = ผ่าน
assert not m["cyl"]["ok"] and not m["add"]["ok"] and not m["dia"]["ok"]         # Claude อ่านได้คนเดียว / สองซองในรูป / Claude ไม่แน่ใจ = ต้องดู
assert not C.merge(dict(sph=W("+1.50", "ไม่เห็นเครื่องหมาย + / -")), G(sph="+1.50"))["sph"]["ok"]   # เครื่องหมายไม่ชัด ห้ามผ่านเอง
m = C.merge(dict(index={**W("1.50", "x"), "options": ["1.50", "1.56"]}), G(index="1.56")); assert not m["index"]["ok"]   # ค่าจากความจำไม่นับเป็นตัวอ่าน

old, C.key = C.key, lambda: "x"; real = C.read; bad = dict(sph=F("-1.50", False)); q = httpx2.Request("POST", "http://x")
def boom(e):
    def f(jpg): raise e
    return f
def status(n, text): return anthropic.APIStatusError(text, response=httpx2.Response(n, request=q), body=None)
for e, word in ((anthropic.APIConnectionError(request=q), "อินเทอร์เน็ต"), (anthropic.APITimeoutError(request=q), "ช้า"), (status(400, "Your credit balance is too low"), "เครดิต"), (status(529, "x"), "529"), (ValueError("x"), "ไม่สำเร็จ")):
    C.read = boom(e); f, s = C.help_read(bad, b"", False); assert f is bad and word in s, s
C.read = lambda jpg: (G(sph="-1.75", model="K6"), type("U", (), dict(input_tokens=1, output_tokens=1)))
c = A.app.test_client(); H = {"X-Lens": "1"}; B = "http://localhost"; need = C.needed; C.needed = lambda *a: True
d = c.post("/api/scan", data={"photo": open(R + "/tests/img/L00_colon_1.jpg", "rb")}, headers=H, base_url=B).get_json()
assert d["ai"] == "ok" and not d["fields"]["sph"]["ok"] and "-1.75" in d["fields"]["sph"]["options"], d["fields"]
assert c.post("/api/save", json=dict(draft=d["draft"], values={k: f["value"] for k, f in d["fields"].items()}), headers=H, base_url=B).status_code == 200
assert "sph" in A.store.rows()[0]["warn"]   # ป้าย "ควรตรวจ" ต้องตามไปถึงฐานข้อมูล
d = c.post("/api/scan", data={"photo": open(R + "/tests/img/L00_colon_1.jpg", "rb")}, headers=H, base_url=B).get_json(); v = {k: f["value"] for k, f in d["fields"].items()}
unsure = [k for k, f in d["fields"].items() if not f["ok"]]; assert len(unsure) > 1
c.post("/api/save", json=dict(draft=d["draft"], values={**v, "note": "2", "color": "NEW", "sph": "-1.30"}, confirmed=[k for k in unsure if k != "sph"]), headers=H, base_url=B)
assert A.store.rows()[0]["color"] == "NEW" and A.store.rows()[0]["warn"] == [], A.store.rows()[0]["warn"]   # แก้หรือยืนยันแล้ว = ผ่าน
f = A.need_core(dict(model=F("K6"), dia=F("", False))); assert f["model"]["ok"] and not f["sph"]["ok"] and not f["dia"]["ok"] and "add" not in f
C.key, C.read, C.needed = old, real, need
print("CLAUDE MERGE OK")

if "--live" in sys.argv:
    import cv2, time
    for n in ("IMG_0182", "IMG_0183", "IMG_0184"):
        r = ocr.scan(open(f"{R}/tests/real/{n}.HEIC", "rb").read()); jpg = cv2.imencode(".jpg", r["image"], [1, 85])[1].tobytes()
        t = time.time(); got, u = C.read(jpg); t = time.time() - t
        print(f"\n{n}: {t:.1f}s  tokens {u.input_tokens}/{u.output_tokens}  ${(u.input_tokens * 4 + u.output_tokens * 20) / 1e6:.4f}  needed={C.needed(r['fields'], r['sharp'] >= 25)}  unsure={got['unsure']}")
        for f in C.ASK:
            a, b = r["fields"].get(f, {}).get("value", ""), ocr.canon(f, got[f])[0]
            if a or b: print(f"  {f:9} OCR={a!r:28} Claude={b!r:28} {'' if a and b and C._same(a, b) else '<<'}")
