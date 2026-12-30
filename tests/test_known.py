"""ความจำของร้าน: ห้ามเติมค่าสายตา, เติมเฉพาะค่าคงที่ของรุ่น, เตือนเมื่อไม่ตรง  (ไม่ใช้ OCR จึงเร็ว)"""
import os, sys, tempfile
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R + "/server")
import known as K
F = lambda v, ok=True, o=None: dict(value=v, ok=ok, why=[] if ok else ["x"], options=o or [v])
base = dict(type="", index="", coating="", color="", corridor="", warn="", deleted=0, sph="-1.25", dia="70")
row = lambda i, m, b, **k: {**base, "id": i, "model": m, "brand": b, **k}
rows = [row(1, "PO3", "PUPIL", type="PROGRESSIVE", index="1.56", color="BROWN"), row(2, "PO3", "PUPIL", type="PROGRESSIVE", index="1.56", color="GRAY"), row(3, "K6", "TANTAWAN", index="1.49", deleted=1)]
import cv2, numpy as np
blank = cv2.imencode(".jpg", np.full((300, 300, 3), 255, np.uint8))[1].tobytes(); D = tempfile.mkdtemp()
def go(f, lines=()): return K.help_read(f, list(lines), blank, rows, D)
assert K.near("PUPL", "PUPIL") and K.near("NIKQN", "NIKON") and not K.near("HOYA", "HOYO") and not K.near("PUPIL", "PAPEL")
r = go(dict(model=F("PO3"))); assert r["brand"]["value"] == "PUPIL" and not r["brand"]["ok"] and r["type"]["ok"] and r["index"]["value"] == "1.56" and not r["index"]["ok"], r
assert not {"sph", "dia", "add", "cyl", "axis", "eye", "color"} & set(r)          # ค่าของแต่ละซอง และค่าที่เคยมีหลายแบบ ห้ามเติม
r = go(dict(model=F("P03"), brand=F("PUPL", False))); assert r["model"]["value"] == "PO3" and r["brand"]["value"] == "PUPIL" and r["brand"]["ok"], r
r = go(dict(model=F("PO3"), brand=F("PUPIL"), index=F("1.61"))); assert r["index"]["value"] == "1.61" and not r["index"]["ok"] and "1.56" in r["index"]["options"]   # ไม่แก้เอง
r = go(dict(model=F("PO3"), brand=F("HOYA"))); assert "type" not in r and r["brand"] == F("HOYA")   # รหัสซ้ำคนละแบรนด์
r = go(dict(model=F("K6"), brand=F("TANTAWAN"))); assert not r["index"]["ok"]      # จำจากรายการที่ลบแล้ว = ต้องเตือน
r = go(dict(model=F("Comfort")), ["Varilux Comfort"]); assert r["brand"]["value"] == "ESSILOR" and r["brand"]["ok"]
r = go(dict(model=F("X1"), brand=F("NEWBRAND"))); assert r == dict(model=F("X1"), brand=F("NEWBRAND"))   # ของใหม่ ห้ามยุ่ง
B = lambda v, *read: {**F(v, False, list(read)), "read": list(read)}
r = go(dict(model=F("X1"), brand=B("PUPIL", "PUPIL", ".PUPL", "bPUPIL"))); assert r["brand"]["ok"] and r["brand"]["options"] == ["PUPIL"], r
r = go(dict(model=F("X1"), brand=B("PUPIL", "PUPIL", "HOYA"))); assert not r["brand"]["ok"] and r["brand"]["options"] == ["PUPIL", "HOYA"]
print("KNOWN OK")
