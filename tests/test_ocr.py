"""python tests/test_ocr.py [i/n]  เทียบผลอ่านกับเฉลย"""
import sys, os, json, time
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R + "/server")
import ocr
D = R + "/tests/img/"; T = json.load(open(D + "truth.json", encoding="utf-8"))
i, n = map(int, (sys.argv[1] if len(sys.argv) > 1 else "0/1").split("/"))
tot = ok = red = bad = 0; ts = []
for name in sorted(T)[i::n]:
    t = time.time(); r = ocr.scan(open(D + name, "rb").read()); ts.append(time.time() - t); f = r["fields"]
    for k, v in T[name].items():
        if k == "coating": continue
        v = ocr.canon(k, v)[0]; g = f.get(k); tot += 1
        if g and g["value"] == v: ok += 1; red += not g["ok"]
        elif g and g["ok"]: bad += 1; print("!! WRONG-GREEN", name, k, v, g["value"], g["options"], r["lines"])
        else: print("miss/flagged", name, k, v, g and (g["value"], g["why"]))
    for k, g in f.items():
        if k not in T[name] and k not in ("brand", "coating"): print("extra", name, k, g["value"], g["ok"])
print(f"RESULT total={tot} correct={ok} (of which flagged {red}) wrong_green={bad} avg={sum(ts)/len(ts):.1f}s")
