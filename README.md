# Moliya bot — kreditlar va daromad nazorati

Shaxsiy Telegram bot + Mini App. Faqat siz foydalanasiz.

**Nima qiladi:**
- ☀️ Har kuni ertalab (09:00) — 3 kun ichidagi to'lanmagan to'lovlarni va muddati o'tganlarni eslatadi
- 🌙 Kechqurun (19:00) — bugun to'lanishi kerak bo'lib, hali belgilanmaganlarini eslatadi
- 🗓 Har oy 1-sanasida — oylik hisobot; har dushanba — qarzdor mijozlar ro'yxati
- 💸 To'lov qildim / 💰 Pul keldi — 2 bosishda yoziladi
- 📱 Mini App: oy hisoboti, kredit grafiklari, mijozlar qarzi, tarix, sozlamalar
- `/export` — barcha ma'lumotlarni Excel faylda yuboradi

Boshlang'ich ma'lumotlar `SEED_B64` muhit o'zgaruvchisi (gzip+base64 JSON) yoki `seed.json` fayli orqali beriladi — shaxsiy ma'lumot repoda saqlanmaydi.
17 ta mijoz, dekabr to'lovlari) `seed.json` ichida — birinchi ishga tushganda bazaga yoziladi.

---

## 1-qadam. Bot yaratish (2 daqiqa)

1. Telegramda **@BotFather** ni oching → `/newbot`
2. Botga nom bering (masalan `Moliya`) va username (masalan `beksulton_moliya_bot`)
3. BotFather bergan **token**ni saqlab qo'ying (`123456789:AA...` ko'rinishida). Uni hech kimga bermang.
4. **@userinfobot** ga yozing — u sizning **ID** raqamingizni beradi (masalan `123456789`).

## 2-qadam. Serverga joylash (Railway — tavsiya)

Bot 24 soat ishlashi va eslatma yuborishi uchun server kerak. Railway oyiga taxminan **$5**.

1. https://github.com da akkaunt oching → **New repository** (Private) → shu papkadagi barcha fayllarni yuklang
   (*Add file → Upload files*).
2. https://railway.com ga GitHub orqali kiring → **New Project → Deploy from GitHub repo** → reponi tanlang.
3. Loyiha ichida **Variables** bo'limiga qo'shing:
   | Nomi | Qiymati |
   |---|---|
   | `BOT_TOKEN` | BotFather bergan token |
   | `ADMIN_ID` | @userinfobot bergan ID |
   | `DB_PATH` | `/data/finbot.db` |
4. **Settings → Volumes → Add volume**, mount path: `/data` (ma'lumotlar o'chib ketmasligi uchun — **muhim!**)
5. **Settings → Networking → Generate Domain** — `https://....up.railway.app` manzil chiqadi.
6. Variables ga yana qo'shing: `WEBAPP_URL` = o'sha manzil (masalan `https://moliya-production.up.railway.app`)
7. Deploy tugagach, botingizga `/start` yozing ✅

> Mini App ni bot menyusiga BotFather orqali ham qo'shish mumkin: `/mybots` → bot → *Bot Settings → Menu Button* → URL.

## Muqobil: o'z kompyuteringizda ishlatish (Windows)

Mini App uchun HTTPS kerak, shuning uchun kompyuterda **faqat bot va eslatmalar** ishlaydi
(kompyuter yoqiq turishi kerak).

1. https://python.org dan Python 3.10+ o'rnating ("Add Python to PATH" belgisini qo'ying)
2. `start_windows.bat` faylini Notepad'da ochib, `BOT_TOKEN` va `ADMIN_ID` ni yozing
3. `start_windows.bat` ni ikki marta bosing

## Sozlamalar

Mini App → ⚙️ Sozlama:
- dollar kursi, eslatma soatlari, necha kun oldin eslatish
- mijoz qo'shish/o'zgartirish, eski qarzini kiritish
- yangi kredit qo'shish → 🏦 Kreditlar → kredit → *Grafikka to'lov qo'shish* (necha oy takrorlanishini ham yozasiz)

**Tekshirib qo'ying:** Asaka, MacBook, iPad va iPhone to'lov kunlari **har oyning 15-sanasi** deb kiritilgan,
Hayot bank — **10-sana**. Boshqa kun bo'lsa: 🏦 Kreditlar → kredit → grafikdagi sanani bosib o'zgartiring.

## Fayllar
- `app.py` — server (Mini App + API) va ishga tushirish
- `bot.py` — Telegram bot va eslatmalar
- `db.py` — baza va hisob-kitoblar
- `export.py` — Excel eksport
- `webapp/index.html` — Mini App
- `seed.json` — boshlang'ich ma'lumotlar

Tashqi kutubxona kerak emas (faqat Python). `openpyxl` o'rnatilgan bo'lsa `/export` Excel beradi, aks holda CSV.
