"""Asosiy fayl: Mini App + API serveri, eslatmalar va Telegram bot bitta jarayonda ishlaydi.
Ishga tushirish:  python app.py
"""
import hashlib
import hmac
import json
import os
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import db
import bot

PORT = int(os.environ.get("PORT", "8080"))
DEV = os.environ.get("DEV_MODE") == "1"
ROOT = os.path.join(os.path.dirname(__file__), "webapp")


def check_init_data(init_data):
    """Telegram Mini App initData imzosini tekshiradi va foydalanuvchi ID sini qaytaradi."""
    if DEV:
        return bot.ADMIN_ID or 1
    if not init_data or not bot.TOKEN:
        print("auth: initData bo'sh", len(init_data or ""))
        return None
    pairs = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    h = pairs.pop("hash", None)
    if not h:
        print("auth: hash yo'q, maydonlar:", sorted(pairs))
        return None
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot.TOKEN.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), h):
        print("auth: imzo mos emas, maydonlar:", sorted(pairs))
        return None
    if time.time() - int(pairs.get("auth_date", "0")) > 7 * 24 * 3600:
        print("auth: eskirgan")
        return None
    try:
        return json.loads(pairs.get("user", "{}")).get("id")
    except Exception:
        return None


def num(v):
    v = float(v)
    if v != v or v < 0:
        raise ValueError("summa noto'g'ri")
    return v


# ---------- API ----------
def api_get(path, qs):
    m = qs.get("month") or db.month_of(db.today())
    if path == "/api/report":
        return db.month_report(m)
    if path == "/api/soon":
        return {"overdue": db.overdue(), "upcoming": db.upcoming(int(qs.get("days", 14)))}
    if path == "/api/journal":
        return db.journal(qs.get("kind", "loan"), qs.get("month") or None)
    if path == "/api/schedule":
        return db.q("SELECT * FROM schedule WHERE loan_id=? ORDER BY due_date", (int(qs["loan_id"]),))
    if path == "/api/debts":
        return db.debts_summary()
    if path == "/api/settings":
        return {"usd_rate": db.rate(), "start_month": db.start_month(), "remind_hour": db.get_setting("remind_hour", 9),
                "evening_hour": db.get_setting("evening_hour", 19), "remind_days": db.get_setting("remind_days", 3),
                "loans": db.loans(False), "clients": db.clients(False)}
    raise KeyError(path)


def api_post(path, b):
    if path == "/api/loan_payment":
        return {"id": db.add_loan_payment(int(b["loan_id"]), num(b["amount"]), b.get("date") or None, b.get("month") or None, b.get("note", ""))}
    if path == "/api/client_payment":
        return {"id": db.add_client_payment(int(b["client_id"]), num(b["amount"]), b.get("date") or None, b.get("note", ""))}
    if path == "/api/delete":
        table = {"loan": "loan_payments", "client": "client_payments", "schedule": "schedule"}[b["kind"]]
        db.ex(f"DELETE FROM {table} WHERE id=?", (int(b["id"]),))
        return {"ok": True}
    if path == "/api/schedule/save":
        if b.get("id"):
            db.ex("UPDATE schedule SET due_date=?, amount=?, currency=?, include=? WHERE id=?",
                  (b["due_date"], num(b["amount"]), b.get("currency", "UZS"), int(b.get("include", 1)), int(b["id"])))
        else:
            n = max(1, int(b.get("repeat", 1)))
            for k in range(n):
                d = b["due_date"]
                if k:
                    mm = db.month_add(d[:7], k)
                    day = min(int(d[8:10]), 28)
                    d = f"{mm}-{day:02d}"
                db.ex("INSERT INTO schedule(loan_id,due_date,amount,currency,include) VALUES(?,?,?,?,1)",
                      (int(b["loan_id"]), d, num(b["amount"]), b.get("currency", "UZS")))
        return {"ok": True}
    if path == "/api/client/save":
        if b.get("id"):
            db.ex("UPDATE clients SET name=?, monthly_fee=?, old_debt=?, active=? WHERE id=?",
                  (b["name"].strip(), num(b["monthly_fee"]), num(b.get("old_debt", 0)), int(b.get("active", 1)), int(b["id"])))
        else:
            db.ex("INSERT INTO clients(name,monthly_fee,old_debt) VALUES(?,?,?)",
                  (b["name"].strip(), num(b["monthly_fee"]), num(b.get("old_debt", 0))))
        return {"ok": True}
    if path == "/api/loan/save":
        if b.get("id"):
            sb = b.get("start_balance")
            sb = None if sb in ("", None) else num(sb)
            db.ex("UPDATE loans SET name=?, bank=?, note=?, active=?, start_balance=? WHERE id=?",
                  (b["name"].strip(), b.get("bank", ""), b.get("note", ""), int(b.get("active", 1)), sb, int(b["id"])))
        else:
            sb = b.get("start_balance")
            sb = None if sb in ("", None) else num(sb)
            db.ex("INSERT INTO loans(name,bank,note,start_balance) VALUES(?,?,?,?)", (b["name"].strip(), b.get("bank", ""), b.get("note", ""), sb))
        return {"ok": True}
    if path == "/api/settings":
        for k in ("usd_rate", "remind_hour", "evening_hour", "remind_days"):
            if k in b and b[k] not in ("", None):
                db.set_setting(k, float(b[k]) if k == "usd_rate" else int(b[k]))
        return {"ok": True}
    raise KeyError(path)


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        if "/api/" in (self.path or ""):
            print("http:", fmt % a)

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _auth(self):
        uid = check_init_data(self.headers.get("X-Init-Data", ""))
        if not uid or (bot.ADMIN_ID and uid != bot.ADMIN_ID):
            if uid:
                print("auth: boshqa foydalanuvchi", uid)
            self._send(403, {"error": "Ruxsat yo'q"})
            return False
        return True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(ROOT, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if u.path == "/health":
            return self._send(200, {"ok": True})
        if u.path.startswith("/api/"):
            if not self._auth():
                return
            try:
                qs = dict(urllib.parse.parse_qsl(u.query))
                return self._send(200, api_get(u.path, qs))
            except KeyError:
                return self._send(404, {"error": "topilmadi"})
            except Exception as e:
                traceback.print_exc()
                return self._send(400, {"error": str(e)})
        self._send(404, {"error": "topilmadi"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self._auth():
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            b = json.loads(self.rfile.read(n) or b"{}")
            return self._send(200, api_post(u.path, b))
        except KeyError as e:
            return self._send(400, {"error": f"maydon yetishmaydi: {e}"})
        except Exception as e:
            traceback.print_exc()
            return self._send(400, {"error": str(e)})


def scheduler():
    while True:
        try:
            bot.reminder_tick()
        except Exception:
            traceback.print_exc()
        time.sleep(60)


def main():
    db.init()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Mini App serveri: http://0.0.0.0:{PORT}")
    if not bot.TOKEN:
        print("BOT_TOKEN berilmagan — faqat web server ishlayapti.")
        while True:
            time.sleep(3600)
    if not bot.ADMIN_ID:
        print("DIQQAT: ADMIN_ID berilmagan — bot hech kimga javob bermaydi.")
    threading.Thread(target=scheduler, daemon=True).start()
    print("Bot ishga tushdi.")
    bot.run_polling()


if __name__ == "__main__":
    main()
