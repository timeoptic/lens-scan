"""ให้ Claude ช่วยอ่านเฉพาะรูปที่ OCR ในเครื่องไม่แน่ใจ (ใช้ ANTHROPIC_API_KEY จากไฟล์ .env)
ใช้ไม่ได้ด้วยเหตุใดก็ตาม = คืนผล OCR ในเครื่องตามเดิม"""
import base64, json, logging, os, re
import anthropic
import ocr

ENV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
MODEL = "claude-haiku-5-5"
log = logging.getLogger("lens.claude")

ASK = {
    "brand": "Brand name, usually the largest logo, e.g. TANTAWAN",
    "model": "Model name or short model code, without the brand, e.g. K6",
    "eye": "R or L, only if the label marks which eye the lens is for",
    "sph": "Sphere with its printed sign, e.g. -1.50",
    "cyl": "Cylinder with its printed sign",
    "axis": "Axis in degrees, digits only",
    "add": "Addition, e.g. +2.00",
    "dia": "Diameter in mm without the unit, e.g. 70 or 70/28",
    "bc": "Base curve",
    "index": "Refractive index, e.g. 1.56",
    "corridor": "Corridor length in mm, digits only",
    "type": "Lens type in capitals without the word LENS, including segment shape and ASPHERIC if printed, e.g. PROGRESSIVE, BIFOCAL ROUND TOP or SINGLE VISION ASPHERIC",
    "coating": "All coating and blue/UV filter codes, joined even if printed on separate lines, without ASPHERIC, e.g. BLUE UV415 HMC or BLUE UV420 EMI HMC",
    "color": "Lens colour as printed, e.g. PHOTOCHROMIC BROWN",
    "lot": "Lot or batch number",
}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": [*ASK, "unsure"],
    "properties": {
        **{k: {"type": "string", "description": d, **({"enum": ["", "R", "L"]} if k == "eye" else {})} for k, d in ASK.items()},
        "unsure": {"type": "array", "items": {"type": "string", "enum": list(ASK)}, "description": "Fields you filled in but could not read clearly"},
    },
}
PROMPT = """This photo shows the packet of a spectacle lens. Copy the values printed on it into the fields.
The values go into a shop's stock records, so a wrong value is worse than an empty one. Copy only what is printed: never work out, round or complete a value from what is usual for lenses. Use an empty string for anything that is not printed or not readable. Look closely at plus and minus signs and decimal points, and list any field you could not read clearly in "unsure"."""

def key():
    if os.environ.get("LENS_AI") == "0": return ""      # ชุดทดสอบปิดไว้ ไม่ให้เสียเงิน
    try: lines = open(ENV, encoding="utf-8-sig").read().splitlines()
    except OSError: return ""
    for t in lines:
        m = re.fullmatch(r"\s*ANTHROPIC_API_KEY\s*=\s*(.*?)\s*", t)
        if m: return m[1].strip("\"'")
    return ""

def needed(fields, clear):
    """ส่งให้ Claude เมื่อรูปไม่ชัด มีช่องที่ไม่แน่ใจ หรือไม่พบรุ่น / SPH"""
    return not clear or any(not fields[k]["ok"] for k in ASK if k in fields) or any(not fields.get(k, {}).get("value") for k in ("model", "sph"))

def read(jpg):
    """ส่งรูป คืน (ค่าที่อ่านได้, การใช้ token)"""
    client = anthropic.Anthropic(api_key=key(), max_retries=1, timeout=anthropic.Timeout(40.0, connect=5.0))
    r = client.messages.create(
        model=MODEL, max_tokens=16000,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}},
            {"type": "text", "text": PROMPT}]}])
    if r.stop_reason != "end_turn": raise ValueError(f"stop_reason={r.stop_reason}")
    return json.loads(next(b.text for b in reversed(r.content) if b.type == "text")), r.usage

def _same(a, b):
    try: return float(a) == float(b)
    except ValueError: return ocr.plain(a) == ocr.plain(b)

def merge(fields, got):
    """รวมผล: ไม่แก้ค่าที่ OCR มั่นใจแล้ว แค่เตือนเมื่อค่าตัวเลขไม่ตรงกัน"""
    out = dict(fields)
    for f in ASK:
        v, warn = ocr.canon(f, got.get(f))
        if not v: continue
        old = fields.get(f) or dict(value="", ok=False, why=[], options=[])
        if old["value"] and warn in ("ไม่ใช่ตัวเลข", "รูปแบบไม่ปกติ"): continue   # ค่าใช้ไม่ได้ ไม่เอามาแทนค่าเดิม
        same = bool(old["value"]) and _same(old["value"], v)
        why = " ".join(old["why"]); clean = not warn and f not in got["unsure"]
        nosign = "เครื่องหมาย" in why   # เครื่องหมาย + / - มองไม่เห็น = ต้องให้คนดูเสมอ
        if old["ok"]:
            if same or not (f in ocr.NUM or f == "eye"): continue
            out[f] = dict(value=old["value"], ok=False, why=["Claude อ่านได้ไม่ตรงกัน"], options=[old["value"], v], ai=False)
        elif not same and clean and not nosign and "หลายค่า" not in why and any(_same(x, v) for x in old.get("read", [])):
            out[f] = {**old, "value": v, "ok": True, "why": [], "ai": True}   # ตัวอ่านในเครื่องอย่างน้อย 1 ตัวกับ Claude อ่านตรงกัน
        elif same:
            why = [warn] if warn else old["why"] if nosign else ["Claude อ่านได้เหมือนกัน แต่ไม่แน่ใจ"] if f in got["unsure"] else []
            out[f] = {**old, "ok": not why, "why": why, "ai": True}
        else:
            out[f] = dict(value=v, ok=False, why=[warn or "Claude อ่านให้ ควรตรวจ"], options=list(dict.fromkeys([v, *old["options"]])), ai=True)
    return out

def help_read(fields, jpg, clear):
    """คืน (fields, สถานะ)  สถานะ: None = ไม่ได้ใช้, "ok" = ใช้แล้ว, ข้อความอื่น = สาเหตุที่ใช้ไม่ได้"""
    if not key() or not needed(fields, clear): return fields, None
    try:
        got, usage = read(jpg)
        log.warning("claude ok: input %s output %s tokens", usage.input_tokens, usage.output_tokens)
        return merge(fields, got), "ok"
    except anthropic.AuthenticationError: why = "API key ใช้ไม่ได้"
    except anthropic.PermissionDeniedError: why = "API key ไม่มีสิทธิ์ใช้โมเดลนี้"
    except anthropic.RateLimitError: why = "ใช้งานถี่เกินกำหนด"
    except anthropic.APIStatusError as e:
        log.warning("claude %s: %s", e.status_code, e.message)
        why = "เครดิต API หมด" if "credit balance" in str(e.message) else f"ระบบ Claude ขัดข้อง ({e.status_code})"
    except anthropic.APITimeoutError: why = "Claude ตอบช้าเกินไป"
    except anthropic.APIConnectionError: why = "ต่ออินเทอร์เน็ตไม่ได้"
    except Exception:
        log.exception("claude"); why = "Claude อ่านรูปนี้ไม่สำเร็จ"
    return fields, why
