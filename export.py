"""Ma'lumotlarni Excel (openpyxl bo'lsa) yoki CSV-zip ko'rinishida eksport qilish."""
import csv
import io
import zipfile

import db


def tables():
    m = db.month_of(db.today())
    rep = db.month_report(m)
    return {
        "Kredit tolovlari": (["Sana", "Kredit", "Oy", "Summa", "Izoh"],
                             [[p["pay_date"], p["name"], p["month"], p["amount"], p["note"]] for p in db.journal("loan", limit=100000)]),
        "Mijoz tolovlari": (["Sana", "Mijoz", "Summa", "Izoh"],
                            [[p["pay_date"], p["name"], p["amount"], p["note"]] for p in db.journal("client", limit=100000)]),
        "Mijozlar qarzi": (["Mijoz", "Oylik", "Eski qarz", "Jami kerak", "Jami toladi", "Qarz", "Necha oy"],
                           [[c["name"], c["fee"], c["old_debt"], c["due"], c["paid"], c["debt"], round(c["debt_months"], 1)] for c in rep["clients"]]),
        "Grafik": (["Kredit", "Sana", "Summa", "Valyuta", "Rejada"],
                   [[r["name"], r["due_date"], r["amount"], r["currency"], "Ha" if r["include"] else "Yo'q"]
                    for r in db.q("SELECT s.*, l.name FROM schedule s JOIN loans l ON l.id=s.loan_id ORDER BY s.due_date")]),
    }


def build():
    t = tables()
    stamp = db.today().isoformat()
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        wb.remove(wb.active)
        for name, (head, rows) in t.items():
            ws = wb.create_sheet(name)
            ws.append(head)
            for c in ws[1]:
                c.font = Font(bold=True)
            for r in rows:
                ws.append(r)
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = 18
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue(), f"moliya_{stamp}.xlsx"
    except ImportError:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, (head, rows) in t.items():
                s = io.StringIO()
                w = csv.writer(s)
                w.writerow(head)
                w.writerows(rows)
                z.writestr(name + ".csv", "﻿" + s.getvalue())
        return buf.getvalue(), f"moliya_{stamp}.zip"
