"""Ma'lumotlar bazasi va barcha hisob-kitob mantiqi (faqat Python standart kutubxonasi)."""
import json
import os
import sqlite3
import threading
import datetime as dt

TZ = dt.timezone(dt.timedelta(hours=5))  # Toshkent vaqti (UTC+5)
DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "data", "finbot.db"))
SEED_PATH = os.path.join(os.path.dirname(__file__), "seed.json")
_lock = threading.RLock()
TOL = 1000  # 1 000 so'mdan kam farq to'langan deb hisoblanadi

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS loans (id INTEGER PRIMARY KEY, name TEXT UNIQUE, bank TEXT, note TEXT, active INTEGER DEFAULT 1,
    start_balance REAL);
CREATE TABLE IF NOT EXISTS schedule (id INTEGER PRIMARY KEY, loan_id INTEGER, due_date TEXT, amount REAL,
    currency TEXT DEFAULT 'UZS', include INTEGER DEFAULT 1, principal REAL);
CREATE TABLE IF NOT EXISTS loan_payments (id INTEGER PRIMARY KEY, loan_id INTEGER, pay_date TEXT, month TEXT,
    amount REAL, note TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS clients (id INTEGER PRIMARY KEY, name TEXT UNIQUE, monthly_fee REAL, old_debt REAL DEFAULT 0,
    active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS client_payments (id INTEGER PRIMARY KEY, client_id INTEGER, pay_date TEXT, amount REAL,
    note TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS sent (key TEXT PRIMARY KEY, at TEXT);
"""


def now():
    return dt.datetime.now(TZ)


def today():
    return now().date()


def month_of(d):
    if isinstance(d, str):
        return d[:7]
    return d.strftime("%Y-%m")


def month_add(m, k):
    y, mo = int(m[:4]), int(m[5:7])
    t = y * 12 + (mo - 1) + k
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def months_between(a, b):
    """b - a, oylarda ('2026-12','2027-02') -> 2"""
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def q(sql, args=(), one=False):
    with _lock:
        c = conn()
        try:
            cur = c.execute(sql, args)
            rows = [dict(r) for r in cur.fetchall()]
            c.commit()
            return (rows[0] if rows else None) if one else rows
        finally:
            c.close()


def ex(sql, args=()):
    with _lock:
        c = conn()
        try:
            cur = c.execute(sql, args)
            c.commit()
            return cur.lastrowid
        finally:
            c.close()


def load_seed():
    b64 = os.environ.get("SEED_B64", "").strip()
    if b64:
        import base64, gzip
        return json.loads(gzip.decompress(base64.b64decode(b64)).decode("utf-8"))
    if os.path.exists(SEED_PATH):
        return json.load(open(SEED_PATH, encoding="utf-8"))
    return None


def migrate():
    """Eski bazaga yangi ustunlarni qo'shadi va seed'dan asosiy qarz ma'lumotlarini to'ldiradi."""
    with _lock:
        c = conn()
        cols = {r[1] for r in c.execute("PRAGMA table_info(loans)")}
        if "start_balance" not in cols:
            c.execute("ALTER TABLE loans ADD COLUMN start_balance REAL")
        cols = {r[1] for r in c.execute("PRAGMA table_info(schedule)")}
        if "principal" not in cols:
            c.execute("ALTER TABLE schedule ADD COLUMN principal REAL")
        c.commit()
        c.close()
    if get_setting("principal_migrated_v2"):
        return
    data = load_seed()
    if not data or not any(l.get("start_balance") is not None for l in data.get("loans", [])):
        return  # seed'da asosiy qarz ma'lumoti yo'q — keyingi ishga tushishda qayta uriniladi
    ids = {r["name"]: r["id"] for r in q("SELECT id,name FROM loans")}
    for l in data["loans"]:
        if l["name"] not in ids:
            ids[l["name"]] = ex("INSERT INTO loans(name,bank,note) VALUES(?,?,?)", (l["name"], l.get("bank", ""), l.get("note", "")))
        if l.get("start_balance") is not None:
            ex("UPDATE loans SET start_balance=? WHERE id=?", (l["start_balance"], ids[l["name"]]))
    for x in data["schedule"]:
        if x.get("principal") is not None:
            ex("UPDATE schedule SET principal=? WHERE loan_id=? AND due_date=?",
               (x["principal"], ids[x["loan"]], x["date"]))
    for k, v in data.get("settings", {}).items():
        if get_setting(k) is None:
            set_setting(k, v)
    set_setting("principal_migrated_v2", True)


def init():
    with _lock:
        c = conn()
        c.executescript(SCHEMA)
        empty = c.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 0
        c.commit()
        c.close()
    if empty:
        data = load_seed()
        if data:
            seed(data)
    migrate()


def seed(data):
    for k, v in data["settings"].items():
        set_setting(k, v)
    for l in data["loans"]:
        ex("INSERT OR IGNORE INTO loans(name,bank,note,start_balance) VALUES(?,?,?,?)",
           (l["name"], l.get("bank", ""), l.get("note", ""), l.get("start_balance")))
    ids = {r["name"]: r["id"] for r in q("SELECT id,name FROM loans")}
    for s in data["schedule"]:
        ex("INSERT INTO schedule(loan_id,due_date,amount,currency,include,principal) VALUES(?,?,?,?,?,?)",
           (ids[s["loan"]], s["date"], s["amount"], s.get("currency", "UZS"), s.get("include", 1), s.get("principal")))
    for cl in data["clients"]:
        ex("INSERT OR IGNORE INTO clients(name,monthly_fee,old_debt) VALUES(?,?,?)", (cl["name"], cl["fee"], cl.get("old_debt", 0)))
    if any(l.get("start_balance") is not None for l in data["loans"]):
        set_setting("principal_migrated_v2", True)
    for p in data.get("loan_payments", []):
        add_loan_payment(ids[p["loan"]], p["amount"], p["date"], p.get("month"), p.get("note", ""))
    cids = {r["name"]: r["id"] for r in q("SELECT id,name FROM clients")}
    for p in data.get("client_payments", []):
        add_client_payment(cids[p["client"]], p["amount"], p["date"], p.get("note", ""))


# ---------- sozlamalar ----------
def get_setting(k, default=None):
    r = q("SELECT value FROM settings WHERE key=?", (k,), one=True)
    if not r:
        return default
    try:
        return json.loads(r["value"])
    except Exception:
        return r["value"]


def set_setting(k, v):
    ex("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))


def rate():
    return float(get_setting("usd_rate", 12000))


def start_month():
    return get_setting("start_month", "2026-12")


# ---------- yozuvlar ----------
def add_loan_payment(loan_id, amount, pay_date=None, month=None, note=""):
    pay_date = pay_date or today().isoformat()
    month = month or month_of(pay_date)
    return ex("INSERT INTO loan_payments(loan_id,pay_date,month,amount,note,created) VALUES(?,?,?,?,?,?)",
              (loan_id, pay_date, month, float(amount), note, now().isoformat()))


def add_client_payment(client_id, amount, pay_date=None, note=""):
    pay_date = pay_date or today().isoformat()
    return ex("INSERT INTO client_payments(client_id,pay_date,amount,note,created) VALUES(?,?,?,?,?)",
              (client_id, pay_date, float(amount), note, now().isoformat()))


def loans(active_only=True):
    return q("SELECT * FROM loans" + (" WHERE active=1" if active_only else "") + " ORDER BY id")


def clients(active_only=True):
    return q("SELECT * FROM clients" + (" WHERE active=1" if active_only else "") + " ORDER BY id")


def sched_uzs(row, r=None):
    r = r or rate()
    return row["amount"] * (r if row["currency"] == "USD" else 1)


# ---------- kreditlar ----------
def loan_plan(loan_id, month, r=None):
    rows = q("SELECT * FROM schedule WHERE loan_id=? AND include=1 AND substr(due_date,1,7)=?", (loan_id, month))
    return sum(sched_uzs(x, r) for x in rows), rows


def loan_paid(loan_id, month):
    r = q("SELECT COALESCE(SUM(amount),0) s FROM loan_payments WHERE loan_id=? AND month=?", (loan_id, month), one=True)
    return r["s"]


def status(plan, paid):
    if plan <= 0 and paid <= 0:
        return "none"
    if paid >= plan - TOL:
        return "paid"
    if paid > 0:
        return "partial"
    return "unpaid"


def principal_uzs(row, r=None):
    r = r or rate()
    p = row.get("principal")
    if p is None:
        p = row["amount"]
    return p * (r if row["currency"] == "USD" else 1)


def loan_principal_left(loan, r=None):
    """Asosiy qarz qoldig'i: boshlang'ich qoldiq − to'lovlarning asosiy qarzga ketgan qismi.
    Har oy to'lovi o'sha oy grafigidagi qatorlarga sana tartibida taqsimlanadi; har qatorda avval foiz,
    keyin asosiy qarz yopiladi. Rejadan ortiqcha to'lov to'liq asosiy qarzga ketadi."""
    r = r or rate()
    rows = q("SELECT * FROM schedule WHERE loan_id=? AND include=1 ORDER BY due_date", (loan["id"],))
    start = loan.get("start_balance")
    if start is None:
        start = sum(principal_uzs(x, r) for x in rows) if rows else 0
    pays = q("SELECT month, SUM(amount) s FROM loan_payments WHERE loan_id=? GROUP BY month", (loan["id"],))
    if not rows:
        return max(0.0, start - sum(p["s"] for p in pays)), start
    by_month = {}
    for x in rows:
        by_month.setdefault(x["due_date"][:7], []).append(x)
    reduced = 0.0
    for p in pays:
        paid = p["s"]
        cum = 0.0
        for x in by_month.get(p["month"], []):
            amt = sched_uzs(x, r)
            row_paid = max(0.0, min(amt, paid - cum))
            cum += amt
            interest = max(0.0, amt - principal_uzs(x, r))
            reduced += max(0.0, row_paid - interest)
        reduced += max(0.0, paid - cum)
    return max(0.0, start - reduced), start


def loan_remaining_total(loan_id, r=None):
    """Bugundan keyingi (shu oy ham) rejadagi jami to'lovlar, to'langanini ayirib."""
    m = month_of(today())
    rows = q("SELECT * FROM schedule WHERE loan_id=? AND include=1 AND substr(due_date,1,7)>=?", (loan_id, m))
    total = sum(sched_uzs(x, r) for x in rows)
    return max(0.0, total - loan_paid(loan_id, m))


# ---------- mijozlar ----------
def client_paid_total(client_id):
    return q("SELECT COALESCE(SUM(amount),0) s FROM client_payments WHERE client_id=?", (client_id,), one=True)["s"]


def client_state(cl, month=None):
    month = month or month_of(today())
    sm = start_month()
    n = max(0, months_between(sm, month) + 1)
    due = (cl["old_debt"] or 0) + cl["monthly_fee"] * n
    paid = client_paid_total(cl["id"])
    debt = due - paid
    fee = cl["monthly_fee"] or 0
    mb = months_between(sm, month)
    covered = max(0.0, min(fee, paid - (cl["old_debt"] or 0) - fee * mb)) if fee else 0
    last = q("SELECT MAX(pay_date) d FROM client_payments WHERE client_id=?", (cl["id"],), one=True)["d"]
    return {"id": cl["id"], "name": cl["name"], "fee": fee, "old_debt": cl["old_debt"] or 0, "due": due, "paid": paid,
            "debt": debt, "debt_months": (debt / fee) if fee else 0, "covered": covered, "month_left": max(0, fee - covered),
            "month_status": status(fee, covered), "last_payment": last, "active": cl["active"]}


# ---------- hisobotlar ----------
def month_report(month=None):
    month = month or month_of(today())
    r = rate()
    L = []
    for l in loans():
        plan, rows = loan_plan(l["id"], month, r)
        paid = loan_paid(l["id"], month)
        dates = sorted(x["due_date"] for x in rows)
        L.append({"id": l["id"], "name": l["name"], "bank": l["bank"], "plan": plan, "paid": paid,
                  "left": 0 if plan - paid <= TOL else plan - paid, "status": status(plan, paid), "due_dates": dates})
    C = [client_state(c, month) for c in clients()]
    cash_in = q("SELECT COALESCE(SUM(amount),0) s FROM client_payments WHERE substr(pay_date,1,7)=?", (month,), one=True)["s"]
    tp = sum(x["plan"] for x in L)
    tpaid = sum(x["paid"] for x in L)
    income_plan = sum(c["fee"] for c in C)
    return {"month": month, "rate": r, "loans": L, "clients": C,
            "totals": {"plan": tp, "paid": tpaid, "left": sum(x["left"] for x in L), "income_plan": income_plan,
                       "income_covered": sum(c["covered"] for c in C), "cash_in": cash_in,
                       "free_plan": income_plan - tp, "cash_after": cash_in - tpaid,
                       "client_debt": sum(max(0, c["debt"]) for c in C)}}


def due_items(start, end):
    """[start, end] oralig'idagi rejalangan to'lovlar, har biri to'langan/to'lanmaganligi bilan.
    Oy ichida to'lovlar sana tartibida yopiladi deb hisoblanadi."""
    r = rate()
    out = []
    for l in loans():
        months = sorted({month_of(start), month_of(end)} | {month_add(month_of(start), k) for k in range(months_between(month_of(start), month_of(end)) + 1)})
        for m in months:
            plan, rows = loan_plan(l["id"], m, r)
            if not rows:
                continue
            paid = loan_paid(l["id"], m)
            cum = 0
            for x in sorted(rows, key=lambda z: z["due_date"]):
                amt = sched_uzs(x, r)
                left = max(0, min(amt, cum + amt - paid))
                cum += amt
                d = dt.date.fromisoformat(x["due_date"])
                if start <= d <= end:
                    out.append({"loan_id": l["id"], "loan": l["name"], "date": x["due_date"], "amount": amt,
                                "left": left, "currency": x["currency"], "usd": x["amount"] if x["currency"] == "USD" else None,
                                "sched_id": x["id"]})
    return sorted(out, key=lambda z: z["date"])


def upcoming(days=None):
    days = days if days is not None else int(get_setting("remind_days", 3))
    t = today()
    return [x for x in due_items(t, t + dt.timedelta(days=days)) if x["left"] > TOL]


def overdue():
    t = today()
    sm = dt.date.fromisoformat(start_month() + "-01")
    return [x for x in due_items(sm, t - dt.timedelta(days=1)) if x["left"] > TOL]


def journal(kind, month=None, limit=200):
    if kind == "loan":
        sql = "SELECT p.*, l.name FROM loan_payments p JOIN loans l ON l.id=p.loan_id"
        args = ()
        if month:
            sql += " WHERE p.month=? OR substr(p.pay_date,1,7)=?"
            args = (month, month)
    else:
        sql = "SELECT p.*, c.name FROM client_payments p JOIN clients c ON c.id=p.client_id"
        args = ()
        if month:
            sql += " WHERE substr(p.pay_date,1,7)=?"
            args = (month,)
    return q(sql + " ORDER BY p.pay_date DESC, p.id DESC LIMIT ?", args + (limit,))


def debts_summary():
    r = rate()
    out = []
    for l in loans():
        left, start = loan_principal_left(l, r)
        out.append({"id": l["id"], "name": l["name"], "principal_left": left, "start": start,
                    "left": loan_remaining_total(l["id"], r),
                    "last": (q("SELECT MAX(due_date) d FROM schedule WHERE loan_id=? AND include=1", (l["id"],), one=True) or {}).get("d")})
    return out


def was_sent(key):
    return q("SELECT 1 FROM sent WHERE key=?", (key,), one=True) is not None


def mark_sent(key):
    ex("INSERT OR IGNORE INTO sent(key,at) VALUES(?,?)", (key, now().isoformat()))
