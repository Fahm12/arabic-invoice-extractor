"""Generate the synthetic Arabic invoice PDFs used by the tests and the evaluation.

They are drawn with a real shaping engine (arabic-reshaper + python-bidi) and a
real Arabic font, so the text layer behaves like a document produced by an
accounting program: presentation-form glyphs, logical order, RTL columns.

    python scripts/make_samples.py

Every invoice is defined by the data below, and ``data/samples/ground_truth.json``
records what a correct extraction must return.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import arabic_reshaper
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Medium.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)

INVOICES = [
    {
        "file": "invoice_001.pdf",
        "vendor": "شركة النيل للتقنية",
        "number": "INV-2026-0451",
        "date": "2026-11-03",
        "vendor_tax": "512345678",
        "customer": "شركة الدلتا للتجارة",
        "customer_tax": "987654321",
        "currency": "ج.م",
        "items": [
            ("لابتوب نيل بوك برو 14", 2, "32,500.00", "65,000.00"),
            ("شاشة نيل فيو 27", 3, "8,750.00", "26,250.00"),
        ],
        "subtotal": "91,250.00",
        "rate": "14%",
        "tax": "12,775.00",
        "total": "104,025.00",
    },
    {
        "file": "invoice_002.pdf",
        "vendor": "مؤسسة الأمل للتوريدات",
        "number": "AM-2026-118",
        "date": "2026-11-09",
        "vendor_tax": "478112306",
        "customer": "شركة النيل للتقنية",
        "customer_tax": "512345678",
        "currency": "ج.م",
        "items": [
            ("ورق تصوير A4 رزمة 500", 40, "145.00", "5,800.00"),
            ("حبر طابعة أسود", 6, "890.00", "5,340.00"),
            ("دباسة مكتب", 10, "75.00", "750.00"),
            ("أظرف بريد كبيرة", 25, "12.00", "300.00"),
        ],
        "subtotal": "12,190.00",
        "rate": "14%",
        "tax": "1,706.60",
        "total": "13,896.60",
    },
    {
        "file": "invoice_003.pdf",
        "vendor": "النور للخدمات السحابية",
        "number": "NUR-8891",
        "date": "2026-10-27",
        "vendor_tax": "302998741",
        "customer": "شركة النيل للتقنية",
        "customer_tax": "512345678",
        "currency": "USD",
        "items": [
            ("اشتراك استضافة سنوي", 1, "1,200.00", "1,200.00"),
            ("نسخ احتياطي شهري", 12, "45.00", "540.00"),
        ],
        "subtotal": "1,740.00",
        "rate": "14%",
        "tax": "243.60",
        "total": "1,983.60",
    },
    {
        # Deliberate error: the total does not match subtotal + tax.
        "file": "invoice_004_bad_total.pdf",
        "vendor": "الصفا للأجهزة المكتبية",
        "number": "SF-2026-77",
        "date": "2026-11-15",
        "vendor_tax": "265003114",
        "customer": "شركة النيل للتقنية",
        "customer_tax": "512345678",
        "currency": "ج.م",
        "items": [
            ("ماكينة تغليف", 1, "9,500.00", "9,500.00"),
            ("أكياس تغليف", 20, "35.00", "700.00"),
        ],
        "subtotal": "10,200.00",
        "rate": "14%",
        "tax": "1,428.00",
        "total": "11,200.00",
    },
    {
        # Deliberate error: one line's quantity x price does not equal its total.
        "file": "invoice_005_bad_line.pdf",
        "vendor": "الشرق للتوزيع",
        "number": "SH-2026-3302",
        "date": "2026-11-21",
        "vendor_tax": "199443027",
        "customer": "شركة النيل للتقنية",
        "customer_tax": "512345678",
        "currency": "ج.م",
        "items": [
            ("كرتون تغليف كبير", 15, "120.00", "1,900.00"),
            ("شريط لاصق", 30, "18.00", "540.00"),
        ],
        "subtotal": "2,440.00",
        "rate": "14%",
        "tax": "341.60",
        "total": "2,781.60",
    },
    {
        # A supplier invoice with no tax registration number printed.
        "file": "invoice_006_no_trn.pdf",
        "vendor": "مكتبة المعرفة",
        "number": "MK-5540",
        "date": "2026-11-25",
        "vendor_tax": "",
        "customer": "شركة النيل للتقنية",
        "customer_tax": "512345678",
        "currency": "ج.م",
        "items": [
            ("كتب تدريب فريق المحاسبة", 12, "220.00", "2,640.00"),
        ],
        "subtotal": "2,640.00",
        "rate": "14%",
        "tax": "369.60",
        "total": "3,009.60",
    },
]


def register_font() -> str:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            pdfmetrics.registerFont(TTFont("Arabic", candidate))
            return "Arabic"
    raise SystemExit("no Arabic-capable font found; install fonts-noto-core")


def rtl(text: str) -> str:
    """Shape a string into joined Arabic glyphs for drawing on a canvas.

    Deliberately *not* passed through ``python-bidi``. A bidi-reordered string
    renders correctly but its text layer extracts in visual order, so the words
    of every line come back reversed. These fixtures keep the text layer in
    logical order, which is what a well-behaved producer gives you. A real file
    that only has the visual layer is a different problem, and it is listed in
    the README under limitations rather than hidden here.
    """
    return arabic_reshaper.reshape(text)


def draw_invoice(invoice: dict, path: Path, font: str) -> None:
    page = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    right = width - 50
    page.setFont(font, 16)
    page.drawRightString(right, height - 60, rtl(invoice["vendor"]))
    page.setFont(font, 12)
    page.drawRightString(right, height - 84, rtl("فاتورة ضريبية"))
    page.setFont(font, 10)

    rows = [
        ("رقم الفاتورة", invoice["number"]),
        ("التاريخ", invoice["date"]),
        ("اسم العميل", invoice["customer"]),
        ("الرقم الضريبي للعميل", invoice["customer_tax"]),
    ]
    if invoice["vendor_tax"]:
        rows.insert(2, ("رقم التسجيل الضريبي", invoice["vendor_tax"]))

    # Label and value are separate strings in two columns: a single string would
    # be read back glued together, and the columns keep the line reconstruction
    # honest.
    y = height - 120
    for label, value in rows:
        page.drawRightString(right, y, rtl(label))
        page.drawRightString(right - 230, y, value)
        y -= 18

    # Item table, right to left: description, quantity, unit price, line total.
    columns = {"description": right, "quantity": right - 250, "unit": right - 340, "total": right - 450}
    y -= 16
    page.setFont(font, 10)
    for title, key in (("الوصف", "description"), ("الكمية", "quantity"), ("سعر الوحدة", "unit"), ("الإجمالي", "total")):
        page.drawRightString(columns[key], y, rtl(title))
    page.line(50, y - 4, right, y - 4)
    y -= 20
    for description, quantity, unit_price, line_total in invoice["items"]:
        page.drawRightString(columns["description"], y, rtl(description))
        page.drawRightString(columns["quantity"], y, rtl(str(quantity)))
        page.drawRightString(columns["unit"], y, unit_price)
        page.drawRightString(columns["total"], y, line_total)
        y -= 18

    y -= 12
    for label, value in (
        ("الإجمالي قبل الضريبة", invoice["subtotal"]),
        (f"ضريبة القيمة المضافة {invoice['rate']}", invoice["tax"]),
        ("الإجمالي المستحق", f"{invoice['total']} {invoice['currency']}"),
    ):
        page.setFont(font, 11)
        page.drawRightString(right, y, rtl(label))
        page.drawRightString(right - 230, y, value)
        y -= 20
    page.showPage()
    page.save()


def ground_truth(invoice: dict) -> dict:
    return {
        "file": invoice["file"],
        "invoice_number": invoice["number"],
        "issue_date": invoice["date"],
        "vendor_name": invoice["vendor"],
        "vendor_tax_id": invoice["vendor_tax"] or None,
        "customer_name": invoice["customer"],
        "customer_tax_id": invoice["customer_tax"],
        "currency": "USD" if invoice["currency"] == "USD" else "EGP",
        "subtotal": str(Decimal(invoice["subtotal"].replace(",", ""))),
        "tax_amount": str(Decimal(invoice["tax"].replace(",", ""))),
        "total": str(Decimal(invoice["total"].replace(",", ""))),
        "line_items": [
            {
                "description": description,
                "quantity": str(quantity),
                "unit_price": str(Decimal(unit.replace(",", ""))),
                "line_total": str(Decimal(total.replace(",", ""))),
            }
            for description, quantity, unit, total in invoice["items"]
        ],
        "expects_review": invoice["file"] in {"invoice_004_bad_total.pdf", "invoice_005_bad_line.pdf"},
        "expects_warning": invoice["file"] == "invoice_006_no_trn.pdf",
    }


def main() -> int:
    font = register_font()
    SAMPLES.mkdir(parents=True, exist_ok=True)
    for invoice in INVOICES:
        path = SAMPLES / invoice["file"]
        draw_invoice(invoice, path, font)
        print(f"wrote {path}")
    truth = [ground_truth(invoice) for invoice in INVOICES]
    (SAMPLES / "ground_truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {SAMPLES / 'ground_truth.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
