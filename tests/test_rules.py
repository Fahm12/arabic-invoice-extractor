"""Field extraction from a text fixture, without a PDF in the way."""
from decimal import Decimal

from invoice_extract.extractors.rules import extract

LINES = [
    "شركة النيل للتقنية",
    "فاتورة ضريبية",
    "INV-2026-0451                  رقم الفاتورة",
    "2026-11-03                       التاريخ",
    "512345678          رقم التسجيل الضريبي",
    "اسم العميل                  شركة الدلتا للتجارة",
    "987654321          الرقم الضريبي للعميل",
    "الوصف                        الكمية              سعر الوحدة   الإجمالي",
    "65,000.00   32,500.00                   2            لابتوب نيل بوك برو 14",
    "26,250.00    8,750.00                   3                شاشة نيل فيو 27",
    "91,250.00        الإجمالي قبل الضريبة",
    "12,775.00    14%ضريبة القيمة المضافة",
    "م.ج 104,025.00          الإجمالي المستحق",
]


def test_header_fields_are_read_from_label_value_lines():
    invoice = extract(LINES, "fixture.pdf")
    assert invoice.invoice_number == "INV-2026-0451"
    assert invoice.issue_date.isoformat() == "2026-11-03"
    assert invoice.vendor_name == "شركة النيل للتقنية"
    assert invoice.vendor_tax_id == "512345678"
    assert invoice.customer_name == "شركة الدلتا للتجارة"
    assert invoice.customer_tax_id == "987654321"


def test_totals_and_rate():
    invoice = extract(LINES)
    assert invoice.subtotal == Decimal("91250.00")
    assert invoice.tax_amount == Decimal("12775.00")
    assert invoice.tax_rate == Decimal("14")
    assert invoice.total == Decimal("104025.00")
    assert invoice.currency == "EGP"


def test_line_items_survive_a_right_to_left_table():
    invoice = extract(LINES)
    assert len(invoice.line_items) == 2
    first = invoice.line_items[0]
    assert first.description.startswith("لابتوب")
    assert (first.quantity, first.unit_price, first.line_total) == (
        Decimal("2"),
        Decimal("32500.00"),
        Decimal("65000.00"),
    )


def test_a_description_that_contains_a_number_is_not_read_as_an_amount():
    invoice = extract(["الوصف | الكمية | سعر الوحدة | الإجمالي", "1 | كابل 3 متر | 4 | 50.00 | 200.00"])
    assert invoice.line_items
    assert invoice.line_items[0].description == "كابل 3 متر"
    assert invoice.line_items[0].line_total == Decimal("200.00")
