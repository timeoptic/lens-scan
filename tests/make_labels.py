"""สร้างฉลากเลนส์จำลองสำหรับทดสอบ (หลายแบบ + เอียง/เบลอ/เงา/สะท้อน)"""
import json, random, os
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
import zxingcpp
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "img")
F = "C:/Windows/Fonts/"
def font(n, s): return ImageFont.truetype(F + n, s)
def bar(code):
    b = zxingcpp.create_barcode(code, zxingcpp.BarcodeFormat.EAN13)
    a = np.array(zxingcpp.write_barcode_to_image(b, scale=3)); 
    if a.ndim == 3: a = a[..., 0]
    im = Image.fromarray(a); return im.resize((im.width, 90), 0)

def colon(v, fam, w=900, h=560):
    im = Image.new("RGB", (w, h), "white"); d = ImageDraw.Draw(im)
    b, r = font(fam[0], 54), font(fam[1], 36)
    d.text((40, 30), v["model"], font=b, fill="black")
    d.text((40, 105), f'INDEX {v["index"]}  {v["coating"]}', font=r, fill="black")
    y = 170
    for k in ("sph", "cyl", "axis", "add", "dia", "bc"):
        if k in v:
            t = {"sph": "SPH: ", "cyl": "CYL: ", "axis": "AXIS: ", "add": "ADD:", "dia": "DIA:", "bc": "BC: "}[k] + v[k] + (" mm" if k == "dia" else "")
            d.text((40, y), t, font=r, fill="black"); y += 48
    d.text((480, 190), "LOT: " + v["lot"], font=r, fill="black")
    im.paste(bar(v["barcode"]), (480, 300)); return im

def table(v, fam, w=1000, h=480):
    im = Image.new("RGB", (w, h), "white"); d = ImageDraw.Draw(im)
    b, r = font(fam[0], 50), font(fam[1], 38)
    d.text((40, 30), v["model"], font=b, fill="black")
    d.text((40, 100), v["coating"], font=r, fill="black")
    ks = [k for k in ("sph", "cyl", "axis", "add", "dia") if k in v]
    for i, k in enumerate(ks):
        x = 40 + i * 185
        d.text((x, 180), k.upper(), font=r, fill="black"); d.text((x, 235), v[k], font=r, fill="black")
    d.line((30, 228, w - 30, 228), fill="black", width=2)
    d.text((560, 330), "LOT " + v["lot"], font=r, fill="black")
    im.paste(bar(v["barcode"]), (40, 320)); return im

def photo(im, level, rng):
    """จำลองการถ่ายด้วยมือถือ"""
    a = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR); h, w = a.shape[:2]
    H, W = 2000, 1500; s = rng.uniform(1.15, 1.35); nw, nh = w * s, h * s
    k = [0, .04, .09][level]
    x0, y0 = (W - nw) / 2, (H - nh) / 2
    dst = np.float32([[x0, y0], [x0 + nw, y0], [x0 + nw, y0 + nh], [x0, y0 + nh]])
    dst += np.float32([[rng.uniform(-k, k) * nh for _ in "xy"] for _ in range(4)])
    R = cv2.getRotationMatrix2D((W / 2, H / 2), rng.uniform(-1, 1) * [1, 5, 10][level], 1)
    dst = cv2.transform(dst[None], R)[0]
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), dst.astype(np.float32))
    bg = np.full((H, W, 3), (95, 120, 140), np.uint8)
    o = cv2.warpPerspective(a, M, (W, H), dst=bg, borderMode=cv2.BORDER_TRANSPARENT).astype(np.float32)
    g = np.linspace(1, [.95, .7, .5][level], W)[None, :, None]; o *= g
    if level == 2:
        yy, xx = np.mgrid[:H, :W]; cx, cy = rng.uniform(.3, .8) * W, rng.uniform(.4, .6) * H
        o += 90 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 130 ** 2))[..., None]
    o = cv2.GaussianBlur(o, (0, 0), [.5, 1.2, 2.0][level])
    o += np.random.default_rng(rng.randrange(9999)).normal(0, [2, 6, 10][level], o.shape)
    return np.clip(o, 0, 255).astype(np.uint8)

def main(n=36, seed=7):
    os.makedirs(OUT, exist_ok=True); rng = random.Random(seed); truth = {}
    q = lambda a, b: f"{rng.randrange(int(a*4), int(b*4)+1)/4:+.2f}"
    fams = [("arialbd.ttf", "arial.ttf"), ("tahomabd.ttf", "tahoma.ttf"), ("consolab.ttf", "consola.ttf")]
    models = ["Shamir Autograph III", "HOYA Hilux 1.60", "Essilor Varilux Comfort", "Rodenstock Impression", "ZEISS SmartLife", "Nikon Presio Power", "TOG Freeform HD"]
    for i in range(n):
        v = dict(model=rng.choice(models), index=rng.choice(["1.50", "1.56", "1.60", "1.67", "1.74"]),
                 coating=rng.choice(["Blue Control", "HMC", "Crizal Sapphire", "Photo Grey"]),
                 sph=q(-8, 6), dia=rng.choice(["70/28", "65", "70", "75", "65/70"]),
                 lot=f"{rng.randrange(10**6, 10**7)}", barcode="885" + f"{rng.randrange(10**9):09d}")
        d = [int(c) for c in v["barcode"]]; v["barcode"] += str((10 - (sum(d[::2]) + 3 * sum(d[1::2])) % 10) % 10)
        if i % 2: v["cyl"] = q(-4, -.25); v["axis"] = str(rng.randrange(1, 181))
        if i % 3 != 1: v["add"] = q(.75, 3.5)
        if i == 0: v.update(sph="-1.50", add="+3.00", dia="70/28")
        tb = i % 4 >= 2
        im = (table if tb else colon)(v, fams[i % 3])
        if tb: v.pop("index")
        lv = i % 3 if i else 1
        name = f"L{i:02d}_{'table' if tb else 'colon'}_{lv}.jpg"
        cv2.imwrite(os.path.join(OUT, name), photo(im, lv, rng), [1, 88]); truth[name] = v
    json.dump(truth, open(os.path.join(OUT, "truth.json"), "w", encoding="utf-8"), indent=1)
if __name__ == "__main__": main()
