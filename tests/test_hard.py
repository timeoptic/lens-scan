"""เคสยาก: ต้องไม่มีค่าผิดที่ขึ้นว่าผ่าน"""
import sys, os, json, cv2, numpy as np
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [R + "/server", R + "/tests"]
import ocr
from PIL import Image, ImageDraw, ImageFont
D = R + "/tests/img/"; T = json.load(open(D + "truth.json", encoding="utf-8"))
enc = lambda a: cv2.imencode(".jpg", a, [1, 85])[1].tobytes()
def small(a):
    b = np.full((4032, 3024, 3), 120, np.uint8); s = cv2.resize(a[500:1500], (1100, 733), interpolation=cv2.INTER_AREA); b[1700:2433, 900:2000] = s; return b
V = {"rot90": lambda a: cv2.rotate(a, 0), "rot180": lambda a: cv2.rotate(a, 1), "rot270": lambda a: cv2.rotate(a, 2), "small12MP": small,
     "blur4": lambda a: cv2.GaussianBlur(a, (0, 0), 4), "blur6": lambda a: cv2.GaussianBlur(a, (0, 0), 6), "motion": lambda a: cv2.filter2D(a, -1, np.eye(17) / 17),
     "tiny": lambda a: cv2.resize(cv2.resize(a, None, fx=.22, fy=.22, interpolation=cv2.INTER_AREA), None, fx=2, fy=2)}
names = ["L00_colon_1.jpg", "L07_table_1.jpg", "L09_colon_0.jpg"]
if sys.argv[1] == "label":
    im = Image.new("RGB", (1200, 700), "white"); d = ImageDraw.Draw(im); f = ImageFont.truetype("C:/Windows/Fonts/tahoma.ttf", 48)
    for i, t in enumerate(["เลนส์โปรเกรสซีฟ กรองแสงสีฟ้า", "รุ่น: Super Blue X7", "SPH 1.50", "CYL -0,75  AXIS 090", "ADD +225", "DIA Ø 70/28 mm", "BC 4.00"]): d.text((50, 30 + i * 85), t, font=f, fill="black")
    r = ocr.scan(enc(np.array(im))); print(r["lines"]); [print(k, v["value"], v["ok"], v["why"], v["options"]) for k, v in r["fields"].items()]
else:
    ok = red = bad = miss = 0
    for v in sys.argv[1].split(","):
        for n in names:
            r = ocr.scan(enc(V[v](cv2.imread(D + n))))["fields"]
            for k, t in T[n].items():
                if k in ("coating",): continue
                t = ocr.canon(k, t)[0]; g = r.get(k)
                if g and g["value"] == t: ok += 1; red += not g["ok"]
                elif g and g["ok"]: bad += 1; print("!! WRONG-GREEN", v, n, k, t, g["value"])
                else: miss += 1; print("miss", v, n, k, t, g and g["value"])
    print(f"HARD {sys.argv[1]} correct={ok} flagged={red} missing/flagged-wrong={miss} wrong_green={bad}")
