"""อ่านฉลากเลนส์: อ่าน 3 โมเดลแยกกัน แล้วเทียบผล ค่าไหนไม่ตรงกัน = ต้องให้คนยืนยัน"""
import base64, io, json, os, re, threading
import cv2, numpy as np
import pillow_heif, zxingcpp
from PIL import Image, ImageOps
from rapidocr import RapidOCR, OCRVersion, ModelType, LangRec

pillow_heif.register_heif_opener()
Image.MAX_IMAGE_PIXELS = 120_000_000
_lock = threading.Lock()
_eng = {}

def _mk(ver, typ, lang, score=0.3):
    return RapidOCR(params={"Rec.ocr_version": ver, "Rec.model_type": typ, "Rec.lang_type": lang,
                            "Global.log_level": "warning", "Global.text_score": score})

def engines():
    if not _eng:
        _eng["a"] = _mk(OCRVersion.PPOCRV6, ModelType.MEDIUM, LangRec.CH)
        _eng["b"] = _mk(OCRVersion.PPOCRV5, ModelType.MOBILE, LangRec.EN, 0.0)
        _eng["c"] = _mk(OCRVersion.PPOCRV5, ModelType.MOBILE, LangRec.TH, 0.0)
    return _eng

# ---------- ชนิดข้อมูล ----------
FIELDS = ["brand", "model", "eye", "sph", "cyl", "axis", "add", "dia", "bc", "index", "type", "corridor", "coating", "color", "lot", "barcode", "fda", "maker"]
KEYS = [  # (ชื่อช่อง, รูปแบบคำบนฉลาก)
    ("sph", r"SPHERE|SPHERICAL|SPH\.?|S\.P\.H\.?|(?:POWER|PWR)(?=\s*[:=+-])|ค่าสายตา"),
    ("cyl", r"CYLINDER|CYL\.?|ค่าเอียง"),
    ("axis", r"AXIS|AXE|AX\.?|องศา"),
    ("add", r"ADDITION|ADD\.?"),
    ("dia", r"(?:DIAMETER|DIAM\.?|DIA\.?)\s*[:=]?\s*[Ø∅⌀Φφ]?|[Ø∅⌀Φφ]"),
    ("bc", r"BASE\s*CURVE|BASE(?=\s*[:=]?\s*\d)|B\.C\.?|BC"),
    ("index", r"REFRACTIVE\s*INDEX|INDEX|IND\.|INDICE"),
    ("corridor", r"CORRIDOR"),
    ("coating", r"COATING|COAT"),
    ("color", r"COLOU?R|TINT|สี"),
    ("lot", r"LOT\s*(?:NO\.?|NUMBER)?|BATCH(?:\s*NO\.?)?"),
    ("model", r"MODEL|PRODUCT(?:\s*NAME)?|DESIGN|ITEM(?:\s*NAME)?|รุ่น|ชื่อรุ่น"),
    ("brand", r"BRAND|ยี่ห้อ|แบรนด์"),
]
KEY_RE = re.compile("|".join(f"(?P<{n}>(?<![A-Za-z])(?:{p})(?![A-Za-z]))" for n, p in KEYS), re.I)
NUM = {
    "sph": r"[+-]?\s?\d{1,2}[.]\d{1,2}(?!\d)|PLANO|PL(?![A-Z])|[+-]\s?\d{1,4}(?![\d.])",
    "cyl": r"[+-]?\s?\d{1,2}[.]\d{1,2}(?!\d)|[+-]\s?\d{1,4}(?![\d.])",
    "axis": r"(?<![\d.+-])\d{1,3}(?![\d.])",
    "add": r"[+-]?\s?\d[.]\d{1,2}(?!\d)|\+\s?\d{1,3}(?![\d.])",
    "dia": r"(?<![\d.])\d{2}(?:[.]\d)?(?:\s?[/xX-]\s?\d{2}(?:[.]\d)?)?(?![\d.])",
    "bc": r"(?<![\d.])\d{1,2}(?:[.]\d{1,2})?(?![\d.])",
    "corridor": r"(?<![\d.])\d{1,2}(?:[.]\d)?(?![\d.])",
    "index": r"(?<![\d.+-])1[.][4-9]\d{0,2}(?!\d)",
}
INDEXES = {"1.49", "1.499", "1.50", "1.500", "1.501", "1.53", "1.55", "1.56", "1.58", "1.59", "1.60", "1.61", "1.67", "1.70", "1.71", "1.74", "1.76"}
CATALOG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalog.json"), encoding="utf-8"))   # เพิ่มแบรนด์ได้ในไฟล์นี้
BRANDS = CATALOG["brands"]

COAT_RE = re.compile(r"(?<![A-Z])(?:BLUE[\s-]*(?:CUT|BLOCK|CONTROL)?\s*)?(?:UV\s?\d{3}\s*)?(?:UC|HC|HMC|SHMC|SHC|HCT)(?![A-Z])", re.I)
BLUE_RE = re.compile(r"(?<![A-Z])BLUE[\s-]*(?:CUT|BLOCK|CONTROL)?\s*UV\s?\d{3}(?:\s*(?:EMI|SH))?(?![A-Z])", re.I)
COLOR_RE = re.compile(r"(?:PHOTO\s?CHROMIC|PHOTO|TRANSITIONS?)\s*(?:GR[EA]Y|BROWN|GREEN|BLUE|PINK|PURPLE)|^(?:CLEAR|GR[EA]Y|BROWN|GREEN)$", re.I)
TYPE_RE = re.compile(r"PROGRESSIVE|BI-?FOCAL|TRI-?FOCAL|SINGLE\s*VISION|OFFICE\s*LENS", re.I)
SEG_RE = re.compile(r"(?:ROUND|FLAT|CURVE)[\s-]*TOP|INVISIBLE|SEAMLESS|EXECUTIVE", re.I)
FDA_RE = re.compile(r"(?<!\d)\d{2}-\d-\d-\d-\d{7}(?!\d)")
MAKER_RE = re.compile(r"(?:DISTRIBUTED|IMPORTED|MANUFACTURED)\s*BY\s*:?\s*(\S.*)", re.I)
CODE_RE = re.compile(r"(?!UV|ISO|CE\d)[A-Z]{1,4}-?\d{1,3}[A-Z]?")
NOISE_RE = re.compile(r"TRANSITIONS|\bISO|\bFDA\b|FEATURES|\bTEL\b|ABBE|TINTING|BLOCK|REPELS|RESISTS|PROTECTION|\bDUST\b|SCRATCH|WATER|SMUDGE|MADE IN|CO\.?,?\s*LTD", re.I)

def clean(t):
    t = re.sub(r"[−–—‐‑﹣－ー一]", "-", t)
    t = t.replace("＋", "+").replace("：", ":").replace("．", ".").replace("（", "(").replace("）", ")").replace("／", "/")
    t = re.sub(r"(?<=\d),(?=\d{2}(?!\d))", ".", t)
    t = re.sub(r"(?<=[+\-.\d])[oO](?=[.\d]|\b)", "0", t)
    t = re.sub(r"(?<=\d)\s?\.\s(?=\d)|(?<=\d)\s\.(?=\d)", ".", t)
    return t.strip()

COAT_ORDER = [r"BLUE", r"CUT|BLOCK|CONTROL", r"UV\d{3}", r"EMI|SH", r"UC|HC|HMC|SHMC|SHC|HCT"]
def coat(v):
    """เรียงคำโค้ทติ้งแบบเดียวเสมอ ไม่ว่าใครอ่านหรือซองพิมพ์บรรทัดไหนก่อน  มีคำที่ไม่รู้จัก = ไม่แตะ"""
    w = list(dict.fromkeys(re.sub(r"\bUV\s+(?=\d{3}\b)", "UV", re.sub(r"[\s,/+]+", " ", v.upper())).split()))
    rank = [next((n for n, p in enumerate(COAT_ORDER) if re.fullmatch(p, x)), None) for x in w]
    return re.sub(r"\s+", " ", v) if None in rank else " ".join(x for _, x in sorted(zip(rank, w), key=lambda z: z[0]))

def canon(field, v):
    """คืน (ค่ามาตรฐาน, คำเตือน)  ไม่เดาแก้ตัวเลขเอง: ถ้าน่าสงสัยให้เตือน"""
    v = (v or "").strip()
    if not v: return "", None
    if field == "coating": return coat(v), None
    if field in ("sph", "cyl", "add"):
        s = clean(v).replace(" ", "").upper()
        if s in ("PL", "PLANO"): return "0.00", None
        m = re.fullmatch(r"([+-]?)(\d{1,4})(\.\d{1,2})?", s)
        if not m: return v, "ไม่ใช่ตัวเลข"
        warn = None
        if not m[3] and len(m[2]) >= 3: x, warn = int(m[2]) / 100, "ไม่เห็นจุดทศนิยม"
        else: x = float(m[2] + (m[3] or ""))
        if m[1] == "-": x = -x
        if field != "add" and not m[1] and x: warn = warn or "ไม่เห็นเครื่องหมาย + / -"
        if round(x * 100) % 25 and round(x * 1000) % 125: warn = warn or "ไม่ลงตัวที่ 0.25"
        lo, hi = {"sph": (-30, 30), "cyl": (-12, 12), "add": (.25, 4.5)}[field]
        if not lo <= x <= hi: warn = f"นอกช่วงปกติ ({lo} ถึง {hi})"
        return ("0.00" if x == 0 else f"{x:+.2f}"), warn
    if field == "axis":
        s = v.replace("°", "").strip()
        if not re.fullmatch(r"\d{1,3}", s): return v, "ไม่ใช่ตัวเลข"
        return str(int(s)), None if int(s) <= 180 else "องศาเกิน 180"
    if field == "dia":
        s = re.sub(r"\s|mm\.?", "", v, flags=re.I)
        if not re.fullmatch(r"\d{2}(\.\d)?([/xX-]\d{2}(\.\d)?)?", s): return v, "รูปแบบไม่ปกติ"
        return s, None if 40 <= float(re.match(r"[\d.]+", s)[0]) <= 90 else "นอกช่วงปกติ (40-90)"
    if field == "bc":
        s = clean(v)
        if not re.fullmatch(r"\d{1,2}(\.\d{1,2})?", s): return v, "ไม่ใช่ตัวเลข"
        return s, None if float(s) <= 12 else "นอกช่วงปกติ (0-12)"
    if field == "corridor":
        if not re.fullmatch(r"\d{1,2}(\.\d)?", v): return v, "ไม่ใช่ตัวเลข"
        return v, None if 7 <= float(v) <= 25 else "นอกช่วงปกติ (7-25)"
    if field == "index":
        s = clean(v)
        if not re.fullmatch(r"\d\.\d{1,3}", s): return v, "ไม่ใช่ตัวเลข"
        return s, None if 1.4 <= float(s) <= 2 else "นอกช่วงปกติ"
    return re.sub(r"\s+", " ", v), None

# ---------- แปลงบรรทัด -> ค่า ----------
def plain(t): return re.sub(r"[^A-Z0-9ก-๙]", "", clean(t).upper())

def parse(lines, hint={}):
    """lines = [(ข้อความ, x0, y0, x1, y1)] ในพิกัดที่หมุนตรงแล้ว
    hint = {เลขบรรทัด: ช่อง} ที่ระบบเรียนรู้จากซองที่เคยบันทึก
    คืน {field: [(ค่าดิบ, เลขบรรทัด, มาจากชื่อช่องตรงๆ ไหม)]}"""
    out, used = {}, set()
    toks, heads = [], []
    texts = [clean(l[0]) for l in lines]
    def add(f, v, i, direct=True): out.setdefault(f, []).append((v.strip(), i, direct)); used.add(i)
    for i, f in hint.items(): add(f, texts[i], i)
    for i, t in enumerate(texts):
        if i in hint: continue
        _, x0, y0, x1, y1 = lines[i]
        px = lambda c: x0 + (x1 - x0) * c / max(1, len(t))
        ks = list(KEY_RE.finditer(t))
        for j, m in enumerate(ks):
            f = m.lastgroup; end = ks[j + 1].start() if j + 1 < len(ks) else len(t)
            rest = t[m.end():end]
            if f in NUM:
                v = re.match(r"[\s:=.;(]*(" + NUM[f] + ")", rest, re.I)
            else:
                # ช่องตัวหนังสือต้องมี : หรือ = คั่น (ยกเว้น LOT) กันคำว่า Color/Design ที่เป็นส่วนของชื่อรุ่น
                v = re.match(r"\s*[:=]\s*(\S.*)" if f != "lot" else r"[\s:=.#]*([A-Z0-9][A-Z0-9\-/]{2,})", rest, re.I)
                if f in ("model", "brand", "coating", "color") and not v and not re.fullmatch(r"[\s:=]*", t[:m.start()] + rest): continue
            if v: add(f, v[1], i); toks.append((i, f, px(m.end() + v.start(1)), px(m.end() + v.end(1)), "used"))
            else: heads.append((f, i, px(m.start()), px(m.end()))); used.add(i)
        if not ks: toks.append((i, None, x0, x1, t))
    # ชื่อช่องที่ไม่มีค่าติดกัน: หาทางขวาก่อน แล้วค่อยหาด้านล่าง (ฉลากแบบตาราง)
    cells = []
    for i, f, a, b, t in toks:
        if t == "used": continue
        _, x0, y0, x1, y1 = lines[i]
        for m in re.finditer(r"\S+(?:\s(?=\d))?\S*", t) if re.search(r"\d", t) else []:
            cells.append((m[0], i, x0 + (x1 - x0) * m.start() / len(t), x0 + (x1 - x0) * m.end() / len(t), y0, y1))
    taken = set()
    for f, i, hx0, hx1 in heads:
        _, _, hy0, _, hy1 = lines[i]; hh = hy1 - hy0; cy = (hy0 + hy1) / 2; best = None
        if f not in NUM:
            c = [(l[1] - hx1, k) for k, l in enumerate(lines) if k != i and l[1] >= hx1 - hh and l[2] < cy < l[4] and l[1] - hx1 < 8 * hh and not KEY_RE.search(texts[k])]
            if c: add(f, texts[min(c)[1]], min(c)[1])
            continue
        others = [o for o in heads if o[1] != i or o[2] != hx0]
        for n, (t, k, a, b, y0, y1) in enumerate(cells):
            if n in taken: continue
            m = re.fullmatch(r"[:=(]*(" + NUM[f] + r")(?:\s?mm\.?)?[°)]*", t, re.I)
            if not m: continue
            mid = (y0 + y1) / 2
            if abs(mid - cy) < .6 * hh and a >= hx1 - .3 * hh:
                gap = a - hx1
                if gap > 10 * hh or any(o[0] in NUM and hx1 <= o[2] < a and abs((lines[o[1]][2] + lines[o[1]][4]) / 2 - cy) < .6 * hh for o in others): continue
                d = gap
            elif hh * .4 < mid - cy < 4 * hh and min(b, hx1) - max(a, hx0) > -.3 * hh:
                if any(o[0] in NUM and o[2] < hx1 and o[3] > hx0 and cy < (lines[o[1]][2] + lines[o[1]][4]) / 2 < mid for o in others): continue
                d = 1000 + (mid - cy) * 2 + abs((a + b - hx0 - hx1) / 2)
            else: continue
            if best is None or d < best[0]: best = (d, n, m[1], k)
        if best: taken.add(best[1]); add(f, best[2], best[3])
        else: out.setdefault(f, [])
    # รูปแบบสูตรติดกัน เช่น  -1.50 / -0.75 x 180   หรือ  -1.50 -0.75 x 180
    for i, t in enumerate(texts):
        if i in used: continue
        m = re.search(r"([+-]\d{1,2}\.\d{2})\s*[/ ]?\s*([+-]\d{1,2}\.\d{2})\s*[xX×@]\s*(\d{1,3})(?!\d)", t)
        if m and not out.get("sph"):
            for f, g in (("sph", 1), ("cyl", 2), ("axis", 3)): add(f, m[g], i, False)
    if not out.get("index"):
        for i, t in enumerate(texts):
            if i in used: continue
            for m in re.finditer(NUM["index"], t):
                if m[0] in INDEXES and not out.get("index"): out["index"] = [(m[0], i, False)]
    for i, t in enumerate(texts):
        if not out.get("eye"):
            m = re.fullmatch(r"\W*(?:(R|RIGHT|OD|ขวา)|(L|LEFT|OS|ซ้าย))\W*", t, re.I)
            if m: out["eye"] = [("R" if m[1] else "L", i, True)]; used.add(i)
        if not out.get("brand"):
            for b in BRANDS:
                if re.search(rf"(?<![A-Z]){re.escape(b)}(?![A-Z])", t, re.I): out["brand"] = [(b, i, True)]; break
    for i, t in enumerate(texts):
        for f, rx, g in (("type", TYPE_RE, 0), ("coating", COAT_RE, 0), ("color", COLOR_RE, 0), ("fda", FDA_RE, 0), ("maker", MAKER_RE, 1)):
            m = rx.search(t)
            if m and not out.get(f): add(f, m[g].upper() if f == "type" else m[g], i)
    # โค้ทติ้งพิมพ์แยกบรรทัด เช่น  1.56 HMC / BLUE UV420 EMI  -> BLUE UV420 EMI HMC
    if not out.get("coating") or not re.search(r"UV\s?\d{3}", out["coating"][0][0], re.I):
        b = next(((m[0], i) for i, t in enumerate(texts) if (m := BLUE_RE.search(t))), None)
        if b:
            old = out["coating"][0][0] if out.get("coating") else ""
            out["coating"] = [(f"{b[0].upper()} {old}".strip(), b[1], True)]; used.add(b[1])
    for i, t in enumerate(texts):
        m = SEG_RE.search(t)
        if m and out.get("type"): v, j, d = out["type"][0]; out["type"] = [(f"{v} {m[0].upper()}", j, d)]; used.add(i); break
    # ASPHERIC = รูปทรงผิวเลนส์ ไม่ใช่โค้ทติ้ง: เก็บต่อท้ายชนิดเลนส์
    if out.get("type") and "ASPHERIC" not in out["type"][0][0]:
        m = next((m for t in texts if (m := re.search(r"(?<![A-Z])(?:DOUBLE\s+)?ASPHERIC(?![A-Z])", t, re.I))), None)
        if m: v, j, d = out["type"][0]; out["type"] = [(f"{v} {re.sub(r'\s+', ' ', m[0].upper())}", j, d)]
    # ไม่มีชื่อช่องกำกับ: เดาจากรูปแบบตัวเลข แล้วแจ้งให้ดู
    two = re.search("PROGRESSIVE|FOCAL", out["type"][0][0]) if out.get("type") else None
    for i in sorted(set(range(len(lines))) - used, key=lambda i: (lines[i][2], lines[i][1])):
        for m in re.finditer(r"(?<![\d.])[+-]\s?\d{1,2}\.\d{2}(?!\d)", texts[i]):
            f = "sph" if "sph" not in out else "add" if two and "add" not in out and "+" in m[0] else "cyl" if not two and "cyl" not in out else None
            if f: add(f, m[0], i, "guess")
        m = re.search(r"(?<![\d.])([5-8]\d(?:\s?/\s?\d{2})?)\s?mm", texts[i], re.I)
        if m and "dia" not in out: add("dia", m[1], i, "guess")
    if not out.get("model") or not out.get("brand"):
        # ซองแบบ ยี่ห้อตัวใหญ่ + รหัสรุ่นแยก เช่น TANTAWAN / K6
        med = np.median([l[4] - l[2] for l in lines]) if lines else 0
        c = [(l[4] - l[2], i) for i, l in enumerate(lines) if i not in used and CODE_RE.fullmatch(texts[i].replace(" ", "")) and l[4] - l[2] >= med]
        if c and not out.get("model"): i = max(c)[1]; out["model"] = [(texts[i], i, False)]; used.add(i)
        if out.get("model") and (c or hint):
            if not out.get("brand"):
                b = [(l[4] - l[2], k) for k, l in enumerate(lines) if k not in used and len(re.findall(r"[A-Za-zก-๙]", texts[k])) >= 3 and not NOISE_RE.search(texts[k])]
                if b: k = max(b)[1]; out["brand"] = [(texts[k], k, False)]; used.add(k)
    if not out.get("model"):
        c = [(l[4] - l[2], -l[2], i) for i, l in enumerate(lines) if i not in used and len(re.findall(r"[A-Za-zก-๙]", texts[i])) >= 3 and not NOISE_RE.search(texts[i])]
        c = [z for z in c if texts[z[2]].upper() not in BRANDS] or c
        if c: i = max(c)[2]; out["model"] = [(texts[i], i, False if out.get("brand") else "guess")]; used.add(i)
    return out

# ---------- ภาพ ----------
def load(data):
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((4800, 4800))
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def _detect(im, side=2000):
    k = min(1, side / max(im.shape[:2]))
    r = engines()["a"](cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im, use_det=True, use_cls=True, use_rec=True)
    if getattr(r, "boxes", None) is None: return []
    return [(t, float(s), np.array(b, np.float32) / k) for b, t, s in zip(r.boxes, r.txts, r.scores)]

def _flat(lines):
    """หมุนพิกัดให้บรรทัดตรง ใช้มุมกลางของทุกกล่อง"""
    if not lines: return []
    ang = np.median([np.arctan2(*(b[1] - b[0])[::-1]) for _, _, b in lines])
    R = np.array([[np.cos(ang), np.sin(ang)], [-np.sin(ang), np.cos(ang)]], np.float32)
    res = []
    for t, _, b in lines:
        p = b @ R.T; h = np.linalg.norm(b[3] - b[0]); cy = p[:, 1].mean()
        res.append((t, float(p[:, 0].min()), float(cy - h / 2), float(p[:, 0].max()), float(cy + h / 2)))
    return res

def _score(lines):
    p = parse(_flat(lines)) if lines else {}
    n = sum(bool(p.get(f)) for f in NUM)
    miss = sum(f in p and not p[f] for f in NUM)
    return n * 10 - miss * 4 + sum(s * min(len(t), 20) for t, s, _ in lines) / 40

def _crop(im, box, padx=.45, pady=.12, height=64):
    w, h = np.linalg.norm(box[1] - box[0]), np.linalg.norm(box[3] - box[0])
    if w < 2 or h < 2: return np.full((height, height, 3), 255, np.uint8)
    u, v = (box[1] - box[0]) / w, (box[3] - box[0]) / h
    px, py = h * padx, h * pady
    src = np.float32([box[0] - u * px - v * py, box[1] + u * px - v * py, box[2] + u * px + v * py, box[3] - u * px + v * py])
    # ดึงที่ความละเอียดจริงก่อน แล้วค่อยย่อ กันเส้นบางอย่างเครื่องหมายลบเพี้ยน
    H = int(max(height, h + 2 * py)); W = max(8, int((w + 2 * px) / (h + 2 * py) * H))
    M = cv2.getPerspectiveTransform(src, np.float32([[0, 0], [W, 0], [W, H], [0, H]]))
    o = cv2.warpPerspective(im, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return cv2.resize(o, (max(8, int(W * height / H)), height), interpolation=cv2.INTER_AREA) if H > height else o

def spot(view, box):
    """ภาพขยายเฉพาะจุดที่อ่านค่า ให้คนเทียบด้วยตา"""
    return cv2.imencode(".jpg", _crop(view, np.float32(box), .6, .3, 80), [1, 85])[1].tobytes()

def _find_eye(im, lines):
    """ตัว R / L เดี่ยวๆ มักถูกมองข้าม: ขยายแถบแถวค่าสายตาแล้วหาเฉพาะจุดนั้น"""
    p = parse(_flat(lines)) if lines else {}
    if p.get("eye"): return []
    for f in ("sph", "add", "dia"):
        if not p.get(f): continue
        b = lines[p[f][0][1]][2]; u = b[1] - b[0]; w = np.linalg.norm(u); u = u / w; v = b[3] - b[0]; h = np.linalg.norm(v); v = v / h
        others = [l[2] for l in lines if abs(np.dot(l[2].mean(0) - b.mean(0), v)) < h]
        x = [np.dot(q - b[0], u) for o in others for q in o]; a, z = min(x), max(x)
        for s, e in ((z + .1 * h, z + 7 * h), (a - 7 * h, a - .1 * h)):
            for lo in np.arange(s, e - 1.9 * h, .75 * h):
                q = np.float32([b[0] + u * lo - v * .3 * h, b[0] + u * (lo + 2 * h) - v * .3 * h, b[0] + u * (lo + 2 * h) + v * 1.3 * h, b[0] + u * lo + v * 1.3 * h])
                if q.min() < 0 or (q[:, 0] >= im.shape[1]).any() or (q[:, 1] >= im.shape[0]).any(): continue
                c = _crop(im, q, 0, 0, 64)
                if cv2.cvtColor(c, cv2.COLOR_BGR2GRAY).std() < 6: continue   # พื้นว่าง
                r = engines()["b"](c, use_det=False, use_cls=False)
                if not r.txts or r.txts[0].strip() not in ("R", "L"): continue
                r = [engines()[n](c, use_det=False, use_cls=False) for n in "abc"]
                t = {x.txts[0].strip() if x.txts else "" for x in r}
                if len(t) == 1 and t <= {"R", "L"} and min(float(x.scores[0]) for x in r) > .8: return [(t.pop(), .9, q)]
        break
    return []

def barcodes(im):
    res = {}
    for k in (1, .5):
        for b in zxingcpp.read_barcodes(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im):
            if b.text.strip(): res[b.text.strip()] = str(b.format)
        if res: break
    return res

def scan(data, learned={}):
    with _lock: return _scan(load(data), learned)

def _scan(im, learned={}):
    lines = _detect(im)
    # ภาพตะแคง/กลับหัว: ดูทิศของบรรทัด แล้วเทียบว่าอ่านแบบปกติหรือกลับหัวได้ชัดกว่า
    long = sorted(lines, key=lambda l: -max(np.ptp(l[2][:, 0]), np.ptp(l[2][:, 1])))[:5]
    if long and sum(np.ptp(b[:, 1]) > 1.3 * np.ptp(b[:, 0]) for *_, b in long) > len(long) / 2:
        im = cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE); lines = _detect(im)
        long = sorted(lines, key=lambda l: -np.ptp(l[2][:, 0]))[:5]
    up = down = 0
    for *_, b in long:
        c = _crop(im, b); e = engines()["b"]
        for flip in (0, 1):
            r = e(cv2.rotate(c, cv2.ROTATE_180) if flip else c, use_det=False, use_cls=False)
            v = float(r.scores[0]) * len(r.txts[0]) if r.txts else 0
            if flip: down += v
            else: up += v
    if down > up * 1.1: im = cv2.rotate(im, cv2.ROTATE_180); lines = _detect(im)
    best = _score(lines)
    codes = barcodes(im)   # อ่านจากรูปเต็ม ก่อนครอป
    # ฉลากเล็กในภาพใหญ่: ครอปแล้วอ่านใหม่ที่ความละเอียดเต็ม
    if lines and max(im.shape[:2]) > 1200:
        pts = np.concatenate([b for *_, b in lines]); x0, y0 = pts.min(0); x1, y1 = pts.max(0)
        m = .35 * max(x1 - x0, y1 - y0) + 20; H, W = im.shape[:2]
        x0, y0, x1, y1 = int(max(0, x0 - m)), int(max(0, y0 - m)), int(min(W, x1 + m)), int(min(H, y1 + m))
        if (x1 - x0) * (y1 - y0) < .7 * W * H:
            sub = im[y0:y1, x0:x1]; l2 = _detect(sub)
            if _score(l2) >= best - 1: im, lines = sub, l2
    eye = _find_eye(im, lines); lines += eye
    # อ่านซ้ำทีละบรรทัดจากภาพละเอียดเต็ม ด้วยอีก 2 โมเดล
    alt = {"b": [], "c": []}
    for t, s, b in lines:
        crop = _crop(im, b)
        for n in alt:
            r = engines()[n](crop, use_det=False, use_cls=False)
            alt[n].append((r.txts[0], float(r.scores[0])) if r.txts else ("", 0.0))
    # บรรทัดภาษาไทย: โมเดลหลักไม่รู้จักไทย ใช้ผลจากโมเดลไทย
    thai = set()
    for i, (t, s, b) in enumerate(lines):
        c, cs = alt["c"][i]
        if re.search(r"[ก-๙]{2,}", c) and cs > .6 and (s < .9 or len(c) >= len(t)): lines[i] = (c, cs, b); alt["b"][i] = (c, cs); thai.add(i)
    flat = _flat(lines); hint = {i: learned[plain(l[0])] for i, l in enumerate(lines) if plain(l[0]) in learned}; hint = {i: f for i, f in hint.items() if list(hint.values()).count(f) == 1}; parsed = [parse(flat, hint)]
    for n in ("b", "c"): parsed.append(parse([(alt[n][i][0],) + flat[i][1:] for i in range(len(flat))], hint))
    fields, boxes = {}, {}
    for f in FIELDS:
        got = [q.get(f) for q in parsed]
        if f == "barcode" or all(g is None for g in got) or (f in ("brand", "model") and not got[0]): continue
        vals = [canon(f, g[0][0])[0] if g else "" for g in got]
        src = next((g[0] for g in got if g), None)
        value, warn = canon(f, src[0]) if src else ("", None)
        why = []
        if not src: why.append("อ่านค่าไม่ออก")
        if warn: why.append(warn)
        norm = [re.sub(r"\s", "", x).upper() for x in vals]
        if len(set(norm)) > 1: why.append("AI อ่านได้หลายแบบ")
        if src and src[2] == "guess": why.append("AI เดาช่องให้")
        if src and lines[src[1]][1] < .85: why.append("ภาพไม่ชัด")
        if any(g and len({canon(f, z[0])[0] for z in g}) > 1 for g in got): why.append("พบหลายค่าในรูป")
        fields[f] = dict(value=value, ok=not why, why=why, options=[x for x in dict.fromkeys(vals) if x], read=[x for x in dict.fromkeys(vals) if x])
        if src: boxes[f] = lines[src[1]][2]
    if codes:
        c = list(codes); fields["barcode"] = dict(value=c[0], ok=len(c) == 1, why=[] if len(c) == 1 else ["พบหลายบาร์โค้ด"], options=c)
    k = min(1, 1600 / max(im.shape[:2])); view = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im
    if "eye" not in boxes and any(f in boxes for f in ("sph", "add", "dia")):   # ไม่เจอ R / L: ให้ดูทั้งแถวค่าสายตา
        b = next(boxes[f] for f in ("sph", "add", "dia") if f in boxes); u, v = b[1] - b[0], b[3] - b[0]; h = max(1, np.linalg.norm(v)); u = u / max(1, np.linalg.norm(u))
        x = [np.dot(q - b[0], u) for f in ("sph", "add", "dia") if f in boxes for q in boxes[f]]
        a, z = b[0] + u * (min(x) - 3 * h), b[0] + u * (max(x) + 4 * h); boxes["eye"] = np.float32([a - v * .3, z - v * .3, z + v * 1.3, a + v * 1.3])
    order = sorted(range(len(flat)), key=lambda i: (round(flat[i][2] / max(1, np.median([l[4] - l[2] for l in flat]))), flat[i][1]))
    return dict(fields=fields, lines=[lines[i][0] for i in order], image=view, boxes={f: b * k for f, b in boxes.items()}, sharp=float(cv2.Laplacian(cv2.cvtColor(view, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()))

def warm():
    im = np.full((300, 600, 3), 255, np.uint8); cv2.putText(im, "SPH: -1.50", (40, 150), 0, 2, (0, 0, 0), 4)
    with _lock:
        for e in engines().values(): e(im)
