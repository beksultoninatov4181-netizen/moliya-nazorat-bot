"""Telegram bot: tugmalar, to'lov/daromad yozish, eslatmalar. Faqat standart kutubxona."""
import json
import os
import time
import uuid
import urllib.request
import urllib.error
import datetime as dt

import db

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or 0)
WEBAPP_URL = os.environ.get("WEBAPP_URL", "").strip()
API = f"https://api.telegram.org/bot{TOKEN}/"

state = {}  # chat_id -> {"mode": ..., ...}

OY = ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
ICON = {"paid": "🟢", "partial": "🟡", "unpaid": "🔴", "none": "⚪️"}

BTN_APP = "📱 Ilovani ochish"
BTN_REPORT, BTN_SOON, BTN_PAY, BTN_IN, BTN_DEBT, BTN_ALL = (
    "📊 Bu oy", "⏰ Yaqin to'lovlar", "💸 To'lov qildim", "💰 Pul keldi", "👥 Qarzdor mijozlar", "🏦 Qolgan qarzlar")


# ---------- yordamchi ----------
def fmt(x):
    return f"{round(x):,}".replace(",", " ")


def month_name(m):
    return f"{OY[int(m[5:7])]} {m[:4]}"


def ddmm(d):
    return f"{d[8:10]}.{d[5:7]}"


def parse_amount(t):
    t = t.lower().replace(",", ".").replace(" ", "")
    mult = 1
    for suf, k in (("mln", 1_000_000), ("m", 1_000_000), ("k", 1000), ("ming", 1000)):
        if t.endswith(suf):
            t, mult = t[: -len(suf)], k
            break
    try:
        v = float(t) * mult
        return v if v > 0 else None
    except ValueError:
        return None


def call(method, data=None, timeout=40):
    if not TOKEN:
        print("[BOT_TOKEN yo'q]", method, data)
        return None
    req = urllib.request.Request(API + method, data=json.dumps(data or {}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read()).get("result")
    except urllib.error.HTTPError as e:
        print("Telegram xato:", method, e.code, e.read()[:300])
    except Exception as e:
        print("Telegram ulanish xatosi:", method, e)
    return None


def send_document(chat_id, filename, content, caption=""):
    b = uuid.uuid4().hex
    parts = []
    for k, v in (("chat_id", str(chat_id)), ("caption", caption)):
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{filename}"\r\n'
                 f'Content-Type: application/octet-stream\r\n\r\n'.encode() + content + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(API + "sendDocument", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    try:
        urllib.request.urlopen(req, timeout=60).read()
    except Exception as e:
        print("Fayl yuborishda xato:", e)


def send(chat_id, text, kb=None, inline=None):
    data = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if inline is not None:
        data["reply_markup"] = {"inline_keyboard": inline}
    elif kb:
        data["reply_markup"] = kb
    return call("sendMessage", data)


def main_kb():
    rows = [[BTN_REPORT, BTN_SOON], [BTN_PAY, BTN_IN], [BTN_DEBT, BTN_ALL]]
    kb = [[{"text": t} for t in r] for r in rows]
    if WEBAPP_URL:
        kb.insert(0, [{"text": BTN_APP}])
    return {"keyboard": kb, "resize_keyboard": True}


# ---------- matnlar ----------
def report_text(month=None):
    r = db.month_report(month)
    t = r["totals"]
    lines = [f"📊 <b>{month_name(r['month'])}</b>\n", "<b>Kreditlar:</b>"]
    for l in r["loans"]:
        if l["status"] == "none":
            continue
        extra = f" — qoldi <b>{fmt(l['left'])}</b>" if l["left"] > 0.5 else ""
        d = ", ".join(ddmm(x) for x in l["due_dates"])
        lines.append(f"{ICON[l['status']]} {l['name']} ({d}): {fmt(l['plan'])}{extra}")
    pct = (t["paid"] / t["plan"] * 100) if t["plan"] else 0
    lines += ["", f"Jami reja: <b>{fmt(t['plan'])}</b>", f"To'landi: <b>{fmt(t['paid'])}</b> ({pct:.0f}%)",
              f"Hali to'lash kerak: <b>{fmt(t['left'])}</b>", "",
              "<b>Daromad:</b>", f"Kutilgan: {fmt(t['income_plan'])}", f"Shu oyda kelgan: <b>{fmt(t['cash_in'])}</b>",
              f"Mijozlar umumiy qarzi: {fmt(t['client_debt'])}", "",
              f"Kelgan puldan to'lovlar ayirilsa: <b>{fmt(t['cash_after'])}</b>"]
    return "\n".join(lines)


def soon_text(days=7):
    ov = db.overdue()
    up = db.upcoming(days)
    lines = []
    if ov:
        lines.append("🚨 <b>Muddati o'tgan:</b>")
        lines += [f"• {ddmm(x['date'])} — {x['loan']}: <b>{fmt(x['left'])}</b>" for x in ov]
        lines.append("")
    if up:
        lines.append(f"⏰ <b>Keyingi {days} kun:</b>")
        t = db.today().isoformat()
        for x in up:
            when = "BUGUN" if x["date"] == t else ddmm(x["date"])
            usd = f" (${x['usd']:.0f})" if x["usd"] else ""
            lines.append(f"• {when} — {x['loan']}: <b>{fmt(x['left'])}</b>{usd}")
    if not lines:
        return f"✅ Keyingi {days} kunda to'lanmagan to'lov yo'q."
    return "\n".join(lines)


def debtors_text():
    cs = [db.client_state(c) for c in db.clients()]
    bad = sorted([c for c in cs if c["debt"] > 0.5], key=lambda c: -c["debt"])
    if not bad:
        return "✅ Qarzdor mijoz yo'q."
    lines = ["👥 <b>Qarzdor mijozlar:</b>"]
    for c in bad:
        last = f", oxirgi: {ddmm(c['last_payment'])}" if c["last_payment"] else ""
        lines.append(f"🔴 {c['name']}: <b>{fmt(c['debt'])}</b> ({c['debt_months']:.1f} oy{last})")
    lines.append(f"\nJami: <b>{fmt(sum(c['debt'] for c in bad))}</b>")
    adv = [c for c in cs if c["debt"] < -0.5]
    if adv:
        lines.append("\n🟢 <b>Oldindan to'laganlar:</b>")
        lines += [f"• {c['name']}: {(-c['debt_months']):.1f} oy" for c in adv]
    return "\n".join(lines)


def all_debts_text():
    rows = sorted(db.debts_summary(), key=lambda x: -x["principal_left"])
    lines = ["🏦 <b>Asosiy qarz qoldig'i</b> (foizsiz):"]
    for x in rows:
        if x["principal_left"] > 0.5:
            end = f" · tugaydi {x['last'][:7]}" if x["last"] else ""
            lines.append(f"• {x['name']}: <b>{fmt(x['principal_left'])}</b>{end}")
    lines.append(f"\nJami asosiy qarz: <b>{fmt(sum(x['principal_left'] for x in rows))}</b>")
    lines.append(f"Grafik bo'yicha qolgan to'lovlar (foizi bilan): {fmt(sum(x['left'] for x in rows))}")
    lines.append("<i>Kredit karta va Axiom'da grafik yo'q — qoldiq har to'lovda kamayadi.</i>")
    return "\n".join(lines)


# ---------- eslatmalar ----------
def reminder_tick():
    if not ADMIN_ID:
        return
    n = db.now()
    t = n.date().isoformat()
    h = int(db.get_setting("remind_hour", 9))
    eh = int(db.get_setting("evening_hour", 19))
    if n.hour >= h and not db.was_sent(f"morning-{t}"):
        db.mark_sent(f"morning-{t}")
        up = db.upcoming()
        ov = db.overdue()
        if up or ov:
            send(ADMIN_ID, "☀️ <b>Bugungi eslatma</b>\n\n" + soon_text(int(db.get_setting("remind_days", 3))), main_kb())
        if n.day == 1:
            send(ADMIN_ID, "🗓 <b>Yangi oy boshlandi!</b>\n\n" + report_text())
        if n.weekday() == 0:
            txt = debtors_text()
            if not txt.startswith("✅"):
                send(ADMIN_ID, "📌 <b>Haftalik eslatma</b>\n\n" + txt)
    if n.hour >= eh and not db.was_sent(f"evening-{t}"):
        db.mark_sent(f"evening-{t}")
        today_left = [x for x in db.upcoming(0) if x["date"] == t]
        if today_left:
            lines = ["🌙 <b>Bugun to'lanishi kerak edi, hali belgilanmagan:</b>"]
            lines += [f"• {x['loan']}: <b>{fmt(x['left'])}</b>" for x in today_left]
            lines.append("\nTo'lagan bo'lsangiz, «💸 To'lov qildim» orqali belgilang.")
            send(ADMIN_ID, "\n".join(lines))


# ---------- handlerlar ----------
def loans_inline(prefix):
    m = db.month_of(db.today())
    rows = []
    for l in db.loans():
        plan, _ = db.loan_plan(l["id"], m)
        left = max(0, plan - db.loan_paid(l["id"], m))
        label = f"{l['name']}" + (f" · {fmt(left)}" if left > 0.5 else (" ✅" if plan else ""))
        rows.append([{"text": label, "callback_data": f"{prefix}:{l['id']}"}])
    rows.append([{"text": "❌ Bekor qilish", "callback_data": "cancel"}])
    return rows


def clients_inline(prefix):
    rows = []
    for c in db.clients():
        s = db.client_state(c)
        label = c["name"] + (f" · qarz {fmt(s['debt'])}" if s["debt"] > 0.5 else " ✅")
        rows.append([{"text": label, "callback_data": f"{prefix}:{c['id']}"}])
    rows.append([{"text": "❌ Bekor qilish", "callback_data": "cancel"}])
    return rows


def save_loan_payment(chat, loan_id, amount):
    loan = db.q("SELECT * FROM loans WHERE id=?", (loan_id,), one=True)
    m = db.month_of(db.today())
    db.add_loan_payment(loan_id, amount, note="Bot orqali")
    plan, _ = db.loan_plan(loan_id, m)
    paid = db.loan_paid(loan_id, m)
    st = db.status(plan, paid)
    msg = f"✅ Yozildi: <b>{loan['name']}</b> — {fmt(amount)} so'm\n{month_name(m)}: to'landi {fmt(paid)} / {fmt(plan)} {ICON[st]}"
    if plan - paid > db.TOL:
        msg += f"\nYana to'lash kerak: <b>{fmt(plan - paid)}</b>"
    send(chat, msg, main_kb())


def save_client_payment(chat, client_id, amount):
    db.add_client_payment(client_id, amount, note="Bot orqali")
    c = db.q("SELECT * FROM clients WHERE id=?", (client_id,), one=True)
    s = db.client_state(c)
    if s["debt"] > 0.5:
        tail = f"Qolgan qarzi: <b>{fmt(s['debt'])}</b> ({s['debt_months']:.1f} oy) 🔴"
    elif s["debt"] < -0.5:
        tail = f"Oldindan to'langan: <b>{(-s['debt_months']):.1f} oy</b> 🟢"
    else:
        tail = "Qarzi yo'q 🟢"
    send(chat, f"✅ Yozildi: <b>{c['name']}</b> — {fmt(amount)} so'm\n{tail}", main_kb())


def handle_message(msg):
    chat = msg["chat"]["id"]
    if msg.get("from", {}).get("id") != ADMIN_ID:
        send(chat, "⛔️ Bu shaxsiy bot.")
        return
    text = (msg.get("text") or "").strip()
    st = state.get(chat)

    if text in ("/start", "/menu"):
        state.pop(chat, None)
        send(chat, "Salom! Men sizning kredit va daromad yordamchingizman.\n\n"
                   "Har kuni ertalab yaqinlashayotgan to'lovlarni, kechqurun esa to'lanmay qolganlarini eslataman.",
             main_kb())
        if WEBAPP_URL:
            send(chat, "📱 Ilovani shu tugma orqali oching:", inline=[[{"text": "📱 Ilovani ochish", "web_app": {"url": WEBAPP_URL}}]])
        return
    if text in (BTN_APP, "/app"):
        send(chat, "📱 Ilovani ochish uchun bosing:", inline=[[{"text": "📱 Ilovani ochish", "web_app": {"url": WEBAPP_URL}}]])
        return
    if text in (BTN_REPORT, "/oy"):
        send(chat, report_text(), main_kb()); return
    if text in (BTN_SOON, "/yaqin"):
        send(chat, soon_text(7), main_kb()); return
    if text in (BTN_DEBT, "/qarz"):
        send(chat, debtors_text(), main_kb()); return
    if text in (BTN_ALL, "/qarzlar"):
        send(chat, all_debts_text(), main_kb()); return
    if text in (BTN_PAY, "/tolov"):
        state.pop(chat, None)
        send(chat, "Qaysi kredit uchun to'ladingiz?", inline=loans_inline("pl")); return
    if text in (BTN_IN, "/keldi"):
        state.pop(chat, None)
        send(chat, "Qaysi mijozdan pul keldi?", inline=clients_inline("cl")); return
    if text == "/export":
        do_export(chat); return

    if st and st.get("mode") in ("loan_amount", "client_amount"):
        v = parse_amount(text)
        if not v:
            send(chat, "Summani raqam bilan yozing, masalan: <code>2080207</code> yoki <code>2.5m</code>")
            return
        state.pop(chat, None)
        if st["mode"] == "loan_amount":
            save_loan_payment(chat, st["id"], v)
        else:
            save_client_payment(chat, st["id"], v)
        return
    send(chat, "Pastdagi tugmalardan foydalaning 👇", main_kb())


def handle_callback(cb):
    chat = cb["message"]["chat"]["id"]
    call("answerCallbackQuery", {"callback_query_id": cb["id"]})
    if cb.get("from", {}).get("id") != ADMIN_ID:
        return
    data = cb.get("data", "")
    mid = cb["message"]["message_id"]
    if data == "cancel":
        state.pop(chat, None)
        call("editMessageText", {"chat_id": chat, "message_id": mid, "text": "Bekor qilindi."})
        return
    kind, _, rest = data.partition(":")
    if kind == "pl":
        lid = int(rest)
        loan = db.q("SELECT * FROM loans WHERE id=?", (lid,), one=True)
        m = db.month_of(db.today())
        plan, _ = db.loan_plan(lid, m)
        left = max(0, plan - db.loan_paid(lid, m))
        state[chat] = {"mode": "loan_amount", "id": lid}
        kb = [[{"text": f"✅ {fmt(left)} (qolgan summa)", "callback_data": f"pa:{lid}:{round(left)}"}]] if left > 0.5 else []
        kb.append([{"text": "❌ Bekor qilish", "callback_data": "cancel"}])
        call("editMessageText", {"chat_id": chat, "message_id": mid, "parse_mode": "HTML",
                                 "text": f"<b>{loan['name']}</b>\nShu oy rejasi: {fmt(plan)}, qolgan: {fmt(left)}\n\nQancha to'ladingiz? Summani yozing yoki tugmani bosing.",
                                 "reply_markup": {"inline_keyboard": kb}})
    elif kind == "pa":
        lid, amt = rest.split(":")
        state.pop(chat, None)
        call("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid, "reply_markup": {"inline_keyboard": []}})
        save_loan_payment(chat, int(lid), float(amt))
    elif kind == "cl":
        cid = int(rest)
        c = db.q("SELECT * FROM clients WHERE id=?", (cid,), one=True)
        s = db.client_state(c)
        state[chat] = {"mode": "client_amount", "id": cid}
        kb = [[{"text": f"{n} oylik: {fmt(c['monthly_fee'] * n)}", "callback_data": f"ca:{cid}:{round(c['monthly_fee'] * n)}"}] for n in (1, 2, 3, 4)]
        kb.append([{"text": "❌ Bekor qilish", "callback_data": "cancel"}])
        debt = f"qarzi {fmt(s['debt'])}" if s["debt"] > 0.5 else "qarzi yo'q"
        call("editMessageText", {"chat_id": chat, "message_id": mid, "parse_mode": "HTML",
                                 "text": f"<b>{c['name']}</b> — oylik {fmt(c['monthly_fee'])}, {debt}\n\nQancha keldi? Summani yozing yoki tanlang.",
                                 "reply_markup": {"inline_keyboard": kb}})
    elif kind == "ca":
        cid, amt = rest.split(":")
        state.pop(chat, None)
        call("editMessageReplyMarkup", {"chat_id": chat, "message_id": mid, "reply_markup": {"inline_keyboard": []}})
        save_client_payment(chat, int(cid), float(amt))


def do_export(chat):
    import export
    data, name = export.build()
    send_document(chat, name, data, "Barcha ma'lumotlar")


def setup():
    call("setMyCommands", {"commands": [
        {"command": "oy", "description": "Bu oy hisoboti"},
        {"command": "yaqin", "description": "Yaqin to'lovlar"},
        {"command": "tolov", "description": "To'lov qildim"},
        {"command": "keldi", "description": "Mijozdan pul keldi"},
        {"command": "qarz", "description": "Qarzdor mijozlar"},
        {"command": "qarzlar", "description": "Qolgan kredit qarzlari"},
        {"command": "export", "description": "Excel fayl olish"}]})
    if WEBAPP_URL:
        call("setChatMenuButton", {"menu_button": {"type": "web_app", "text": "Ilova", "web_app": {"url": WEBAPP_URL}}})


def run_polling():
    setup()
    offset = 0
    while True:
        try:
            ups = call("getUpdates", {"offset": offset, "timeout": 30, "allowed_updates": ["message", "callback_query"]}, timeout=40) or []
            for u in ups:
                offset = u["update_id"] + 1
                try:
                    if "message" in u:
                        handle_message(u["message"])
                    elif "callback_query" in u:
                        handle_callback(u["callback_query"])
                except Exception as e:
                    print("Handler xatosi:", repr(e))
        except Exception as e:
            print("Polling xatosi:", e)
            time.sleep(5)
