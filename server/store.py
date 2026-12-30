"""เก็บข้อมูล: SQLite เป็นตัวสำรองที่ปลอดภัย + เขียนลง Excel ทีละแถว (ไม่ทับสิ่งที่ผู้ใช้แก้เองในไฟล์)"""
import bisect, datetime as dt, io, json, os, re, shutil, sqlite3, threading
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formula import Tokenizer
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# (ชื่อในฐานข้อมูล, หัวคอลัมน์ Excel, ความกว้าง)  เรียงข้อมูลหลักก่อน
MAIN = [("model", "ชื่อรุ่น", 26), ("brand", "แบรนด์", 16), ("eye", "ข้าง (R/L)", 11), ("sph", "SPH", 9), ("add", "ADD", 9),
        ("dia", "DIA (mm)", 11), ("index", "INDEX", 9), ("corridor", "CORRIDOR", 12), ("type", "ชนิดเลนส์", 24),
        ("coating", "โค้ทติ้ง", 20), ("color", "สี", 22), ("qty", "จำนวน", 9)]
MORE = [("cyl", "CYL", 9), ("axis", "AXIS", 8), ("bc", "BC", 8), ("lot", "LOT", 14), ("barcode", "บาร์โค้ด", 18), ("fda", "เลข อย.", 20),
        ("maker", "ผู้จำหน่าย", 26), ("note", "หมายเหตุ", 24)]
COLS = [("id", "เลขที่", 8), ("time", "วันเวลา", 17)] + MAIN + [("photo", "รูปภาพ", 10)] + MORE + [("text", "ข้อความทั้งหมดในภาพ", 50)]
SAME = [k for k, *_ in MAIN if k != "qty"] + ["cyl", "axis", "bc"]   # ตรงกันทุกช่องนี้ = เลนส์แบบเดียวกัน
DATA = [k for k, *_ in MAIN + MORE] + ["text"]
SHEET = "ข้อมูลเลนส์"
FMT = {"sph": "+0.00;-0.00;0.00", "cyl": "+0.00;-0.00;0.00", "add": "+0.00;-0.00;0.00", "axis": "0", "qty": "0", "time": "dd/mm/yyyy hh:mm"}

def shift(formula, rows, here):
    """ปรับเลขแถวในสูตรหลังลบแถว rows (เรียงแล้ว)  (here = สูตรอยู่ในชีตเดียวกัน)"""
    tk = Tokenizer(formula)
    for t in tk.items:
        if t.type != "OPERAND" or t.subtype != "RANGE": continue
        sheet, mark, ref = t.value.rpartition("!")
        if (sheet.strip("'") != SHEET) if mark else not here: continue
        m = re.fullmatch(r"(\$?[A-Z]{1,3}\$?)(\d+)(?:(:\$?[A-Z]{1,3}\$?)(\d+))?", ref, re.I)
        if not m: continue
        a = int(m[2]); b = int(m[4] or a)
        a, b = a - bisect.bisect_left(rows, a), b - bisect.bisect_right(rows, b)
        t.value = "#REF!" if b < a else f"{sheet}{mark}{m[1]}{a}" + (f"{m[3]}{b}" if m[3] else "")
    return "=" + "".join(t.value for t in tk.items)

class Conn(sqlite3.Connection):
    def __exit__(self, *a):
        r = super().__exit__(*a); self.close(); return r   # ปิดทุกครั้ง ไม่ล็อกไฟล์ค้าง

class Store:
    def __init__(self, folder):
        self.dir = folder; self.photos = os.path.join(folder, "photos"); self.file = os.path.join(folder, "lens.db"); self.xlsx = os.path.join(folder, "ข้อมูลเลนส์.xlsx")
        os.makedirs(self.photos, exist_ok=True); self.lock = threading.RLock(); self.error = None
        with self.db() as c:
            old = [r["name"] for r in c.execute("PRAGMA table_info(lens)")]
            if "data" in old: c.execute("ALTER TABLE lens RENAME TO lens_old")   # โครงสร้างรุ่นแรก
            c.execute("CREATE TABLE IF NOT EXISTS lens(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, " + ", ".join(f'"{k}" ' + ("INTEGER NOT NULL DEFAULT 1" if k == "qty" else "TEXT NOT NULL DEFAULT ''") for k in DATA) + ", hash TEXT, deleted INTEGER NOT NULL DEFAULT 0, dirty INTEGER NOT NULL DEFAULT 1, warn TEXT NOT NULL DEFAULT '')")
            if old and "data" not in old and "warn" not in old: c.execute("ALTER TABLE lens ADD COLUMN warn TEXT NOT NULL DEFAULT ''")
            # moves = ประวัติการเพิ่มจำนวนแต่ละครั้ง, learned = ข้อความบนซองที่ AI จำได้ว่าเป็นช่องไหน
            c.execute("CREATE TABLE IF NOT EXISTS moves(id INTEGER PRIMARY KEY AUTOINCREMENT, lens_id INTEGER NOT NULL, time TEXT NOT NULL, qty INTEGER NOT NULL, undone INTEGER NOT NULL DEFAULT 0)")
            c.execute("CREATE TABLE IF NOT EXISTS learned(text TEXT PRIMARY KEY, field TEXT NOT NULL)")
            if "data" in old:
                for r in c.execute("SELECT * FROM lens_old").fetchall():
                    d = json.loads(r["data"]); self.insert(c, {"id": r["id"], "time": r["time"], "hash": r["hash"], "deleted": r["deleted"], **{k: d.get(k, "") for k in DATA}, "qty": d.get("qty") or 1})
                c.execute("DROP TABLE lens_old")
    def db(self):
        c = sqlite3.connect(self.file, timeout=10, factory=Conn); c.row_factory = sqlite3.Row; return c
    @staticmethod
    def insert(c, d): return c.execute(f"INSERT INTO lens({','.join(chr(34) + k + chr(34) for k in d)}) VALUES({','.join('?' * len(d))})", list(d.values())).lastrowid
    @staticmethod
    def row(r): return {**{k: str(r[k]) for k in DATA}, "id": r["id"], "time": r["time"], "warn": [w for w in r["warn"].split(",") if w], "last": r["last"] if "last" in r.keys() and r["last"] else r["time"]}
    def rows(self):
        with self.db() as c: return [self.row(r) for r in c.execute("SELECT *, (SELECT MAX(time) FROM moves WHERE lens_id=lens.id AND undone=0) AS last FROM lens WHERE deleted=0 ORDER BY id DESC")]
    def history(self):
        """ทุกแถวรวมที่ลบแล้ว ใช้เป็นความจำของร้าน"""
        with self.db() as c: return [dict(r) for r in c.execute("SELECT * FROM lens ORDER BY id")]
    def find_hash(self, h):
        with self.db() as c:
            r = c.execute("SELECT id FROM lens WHERE hash=? AND deleted=0", (h,)).fetchone(); return r and r["id"]
    @staticmethod
    def same(r): return tuple(re.sub(r"\s", "", str(r.get(k) or "")).upper() for k in SAME)
    def add(self, data, h, jpg, warn=()):
        """ซองเดียวกันทุกช่อง = บวกจำนวนในแถวเดิม  ไม่เหมือน = แถวใหม่"""
        now = dt.datetime.now().isoformat(" ", "seconds"); n = int(data.get("qty") or 1)
        with self.lock:
            old = next((r for r in self.rows() if self.same(r) == self.same(data)), None)
            if old:
                with self.db() as c:
                    c.execute("UPDATE lens SET qty=qty+?, dirty=1, warn=CASE WHEN ?='' THEN '' ELSE warn END WHERE id=?", (n, ",".join(warn), old["id"]))
                    m = c.execute("INSERT INTO moves(lens_id,time,qty) VALUES(?,?,?)", (old["id"], now, n)).lastrowid
                self.sync(); return dict(id=old["id"], move=m, added=n, qty=int(old["qty"]) + n, merged=True)
            i = self.insert_new(data, h, jpg, now, warn, n)
        self.sync(); return dict(id=i[0], move=i[1], added=n, qty=n, merged=False)
    def undo(self, m):
        with self.lock:
            with self.db() as c:
                r = c.execute("SELECT m.*, l.qty AS have FROM moves m JOIN lens l ON l.id=m.lens_id WHERE m.id=? AND m.undone=0 AND l.deleted=0", (m,)).fetchone()
                if not r: return False
                more = c.execute("SELECT 1 FROM moves WHERE lens_id=? AND undone=0 AND id<>?", (r["lens_id"], m)).fetchone()
                if r["have"] <= r["qty"] and more: return False   # จำนวนถูกแก้มือไปแล้ว อย่าลบทั้งแถว
                c.execute("UPDATE moves SET undone=1 WHERE id=?", (m,))
                if r["have"] > r["qty"]: c.execute("UPDATE lens SET qty=qty-?,dirty=1 WHERE id=?", (r["qty"], r["lens_id"]))
                else: c.execute("UPDATE lens SET deleted=1,dirty=1 WHERE id=?", (r["lens_id"],))
            self.sync(); return True
    def learned(self):
        with self.db() as c: return {r["text"]: r["field"] for r in c.execute("SELECT * FROM learned")}
    def learn(self, pairs):
        with self.lock, self.db() as c: c.executemany("INSERT INTO learned(text,field) VALUES(?,?) ON CONFLICT(text) DO UPDATE SET field=excluded.field", pairs)
    def insert_new(self, data, h, jpg, now, warn, n):
        with self.db() as c:
            i = self.insert(c, {"time": now, "hash": h, "warn": ",".join(warn), **{k: v for k, v in data.items() if k in DATA}})
            with open(os.path.join(self.photos, f"{i}.jpg"), "wb") as f: f.write(jpg)
            return i, c.execute("INSERT INTO moves(lens_id,time,qty) VALUES(?,?,?)", (i, now, n)).lastrowid
    def update(self, i, data):
        data = {k: v for k, v in data.items() if k in DATA}
        with self.lock, self.db() as c:
            n = c.execute(f"UPDATE lens SET {','.join(f'{chr(34)}{k}{chr(34)}=?' for k in data)},dirty=1,warn='' WHERE id=? AND deleted=0", [*data.values(), i]).rowcount
        if n: self.sync()
        return bool(n)
    def delete(self, i):
        with self.lock, self.db() as c: c.execute("UPDATE lens SET deleted=1,dirty=1 WHERE id=?", (i,))
        self.sync()
    def backup(self):
        """สำเนาฐานข้อมูลและ Excel ก่อนลบหลายรายการ  สำรองไม่ได้ = ไม่ลบ"""
        base = os.path.join(self.dir, "backup", f"before-clear-{dt.datetime.now():%Y%m%d-%H%M%S-%f}"); os.makedirs(os.path.dirname(base), exist_ok=True)
        src, dst = self.db(), sqlite3.connect(base + ".db")
        try: src.backup(dst)
        finally: src.close(); dst.close()
        try: shutil.copy2(self.xlsx, base + ".xlsx")
        except OSError: pass   # ยังไม่มีไฟล์ หรือเปิดอยู่ใน Excel: ข้อมูลครบอยู่ในไฟล์ .db แล้ว
    def clear(self, ids, gone=1):
        """ลบ (gone=1) หรือกู้คืน (gone=0) หลายรายการ คืนเลขที่ที่เปลี่ยนจริง"""
        with self.lock:
            with self.db() as c: have = {r["id"] for r in c.execute("SELECT id FROM lens WHERE deleted=?", (1 - gone,))}
            ids = [i for i in dict.fromkeys(ids) if i in have]
            if not ids: return []
            if gone: self.backup()
            with self.db() as c: c.executemany("UPDATE lens SET deleted=?,dirty=1 WHERE id=?", [(gone, i) for i in ids])
        self.sync(); return ids
    def rewrite(self, ids):
        """เขียนค่าจากฐานข้อมูลลง Excel ใหม่เฉพาะแถวที่ระบุ"""
        with self.lock, self.db() as c: c.executemany("UPDATE lens SET dirty=1 WHERE id=?", [(i,) for i in ids])
        return self.sync()
    def check(self):
        """ตรวจความสมบูรณ์ของฐานข้อมูล และเทียบกับ Excel ทุกช่อง"""
        with self.lock:
            with self.db() as c:
                healthy = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"; deleted = c.execute("SELECT COUNT(*) FROM lens WHERE deleted=1").fetchone()[0]
            rows = self.rows(); res = dict(healthy=healthy, total=len(rows), qty=sum(int(r["qty"]) for r in rows), deleted=deleted, pending=self.pending(), diff=[], missing=[], extra=[], excel=0,
                                         nophoto=[r["id"] for r in rows if not os.path.exists(os.path.join(self.photos, f"{r['id']}.jpg"))], error=None)
            if not os.path.exists(self.xlsx): res["missing"] = [r["id"] for r in rows]; return res
            try:
                with open(self.xlsx, "rb") as f: wb = load_workbook(io.BytesIO(f.read()), read_only=True)   # ไม่จับไฟล์ค้างแม้อ่านไม่สำเร็จ
                if SHEET not in wb.sheetnames: res["error"] = f'ไม่พบชีต "{SHEET}" ในไฟล์ Excel'; return res
                data = list(wb[SHEET].iter_rows(values_only=True))
            except Exception as e: res["error"] = "เปิดไฟล์ Excel เพื่อตรวจไม่ได้ กรุณาปิดไฟล์แล้วลองใหม่"; return res
            head = {str(h).strip(): n for n, h in enumerate(data[0]) if h} if data else {}
            if "เลขที่" not in head: res["error"] = 'ไม่พบคอลัมน์ "เลขที่" ใน Excel'; return res
            book = {str(r[head["เลขที่"]]): r for r in data[1:] if r[head["เลขที่"]] is not None}; res["excel"] = len(book)
            for r in rows:
                x = book.pop(str(r["id"]), None)
                if x is None: res["missing"].append(r["id"]); continue
                for k, h, _w in MAIN + MORE:
                    want, got = self.cell(k, r[k]), x[head[h]] if h in head else None
                    try: same = abs(float(want) - float(got)) < 1e-9 if isinstance(want, (int, float)) else (want or "") == ("" if got is None else str(got))
                    except (TypeError, ValueError): same = False
                    if not same: res["diff"].append(dict(id=r["id"], field=h, db=r[k], excel="" if got is None else str(got)))
            res["extra"] = list(book); return res
    def pending(self):
        with self.db() as c: return c.execute("SELECT COUNT(*) FROM lens WHERE dirty=1").fetchone()[0]

    @staticmethod
    def cell(k, v):
        if v in ("", None): return None
        if k in ("sph", "cyl", "add"): return float(v)
        if k in ("id", "axis", "qty"): return int(v)
        if k == "time": return dt.datetime.fromisoformat(v)
        return ILLEGAL_CHARACTERS_RE.sub("", str(v))   # อักขระควบคุมทำให้เขียน Excel ไม่ได้ทั้งไฟล์
    def new_book(self):
        wb = Workbook(); ws = wb.active; ws.title = SHEET
        for n, (k, h, w) in enumerate(COLS, 1):
            c = ws.cell(1, n, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="17324D"); c.alignment = Alignment(horizontal="center", vertical="center")
            ws.column_dimensions[get_column_letter(n)].width = w
        ws.row_dimensions[1].height = 24; ws.freeze_panes = "E2"
        first = len(COLS) - len(MORE)
        for n in range(first, len(COLS) + 1): ws.column_dimensions[get_column_letter(n)].outlineLevel = 1; ws.column_dimensions[get_column_letter(n)].hidden = True
        ws.sheet_properties.outlinePr.summaryRight = False; return wb
    def sync(self):
        """เขียนแถวที่ค้างลง Excel  ถ้าไฟล์ถูกเปิดอยู่จะค้างไว้แล้วลองใหม่เอง"""
        with self.lock:
            exists = os.path.exists(self.xlsx)
            with self.db() as c: todo = c.execute("SELECT * FROM lens WHERE dirty=1 ORDER BY id" if exists else "SELECT * FROM lens WHERE deleted=0 ORDER BY id").fetchall()
            if not todo: return True
            tmp = self.xlsx + ".tmp"
            try:
                if exists:
                    with open(self.xlsx, "r+b"): pass   # เปิดใน Excel อยู่ = PermissionError
                    bak = os.path.join(self.dir, "backup"); os.makedirs(bak, exist_ok=True)
                    day = os.path.join(bak, f"ข้อมูลเลนส์-{dt.date.today()}.xlsx")
                    if not os.path.exists(day): shutil.copy2(self.xlsx, day)
                    wb = load_workbook(self.xlsx)
                    if SHEET not in wb.sheetnames: raise ValueError(f'ไม่พบชีต "{SHEET}" ในไฟล์ Excel')
                else: wb = self.new_book()
                ws = wb[SHEET]; col = {str(c.value).strip(): c.column for c in ws[1] if c.value}
                for _, h, _w in COLS:
                    if h not in col: n = max(col.values(), default=0) + 1; ws.cell(1, n, h); col[h] = n
                idc = col["เลขที่"]; at = {int(v): r for r in range(2, ws.max_row + 1) if re.fullmatch(r"\d+", str(v := ws.cell(r, idc).value))}
                last = max(at.values(), default=1)
                for r in range(ws.max_row, 1, -1):
                    if any(c.value is not None for c in ws[r]): last = max(last, r); break
                gone = []
                for t in todo:
                    if t["deleted"]:
                        if t["id"] in at: gone.append(at[t["id"]])
                        continue
                    d = self.row(t); n = at.get(t["id"])
                    if not n: last += 1; n = last; at[t["id"]] = n
                    for k, h, _w in COLS:
                        c = ws.cell(n, col[h])
                        if k == "photo": c.value = "เปิดรูป"; c.hyperlink = f"photos/{t['id']}.jpg"; c.font = Font(color="0563C1", underline="single"); continue
                        c.value = self.cell(k, d.get(k))
                        if isinstance(c.value, str): c.data_type = "s"; c.number_format = "@"   # กันข้อความที่ขึ้นต้น = กลายเป็นสูตร
                        elif k in FMT: c.number_format = FMT[k]
                        c.alignment = Alignment(vertical="top", horizontal="left" if k in ("model", "note", "text", "brand", "coating") else "center", wrap_text=False)
                if gone: self.drop(ws, gone)
                ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{max(2, ws.max_row)}"
                wb.save(tmp); os.replace(tmp, self.xlsx)
                with self.db() as c: c.executemany("UPDATE lens SET dirty=0 WHERE id=?", [(t["id"],) for t in todo])
                self.error = None; return True
            except PermissionError: self.error = "ไฟล์ Excel เปิดอยู่ กรุณาปิดไฟล์ แล้วระบบจะบันทึกลงให้เอง"
            except Exception as e: self.error = f"เขียน Excel ไม่ได้: {e}"
            if os.path.exists(tmp): os.remove(tmp)
            return False
    @staticmethod
    def drop(ws, rows):
        """ลบหลายแถวในรอบเดียว แล้วเลื่อนแถว ลิงก์ และสูตรที่ผู้ใช้เพิ่มเองให้ตรงเหมือนลบใน Excel"""
        rows = sorted(rows); gone = set(rows); cells = {}
        for (r, k), c in sorted(ws._cells.items()):
            if r in gone: continue
            c.row = r - bisect.bisect_left(rows, r); cells[c.row, k] = c
            if c.hyperlink: c.hyperlink.ref = c.coordinate
        ws._cells = cells
        for s in ws.parent.worksheets:
            for c in list(s._cells.values()):
                if c.data_type == "f" and isinstance(c.value, str): c.value = shift(c.value, rows, s.title == ws.title)
