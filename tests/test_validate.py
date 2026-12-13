"""The checks that decide whether an invoice is safe to book."""
from datetime import date
from decimal import Decimal

from invoice_extract.schema import Invoice, LineItem
from invoice_extract.validate import check

TODAY = date(2026, 12, 1)


def invoice(**overrides) -> Invoice:
    base = dict(
        invoice_number="INV-1",
        issue_date=date(2026, 11, 3),
        vendor_name="شركة النيل للتقنية",
        vendor_tax_id="512345678",
        subtotal=Decimal("1000.00"),
        tax_rate=Decimal("14"),
        tax_amount=Decimal("140.00"),
        total=Decimal("1140.00"),
        line_items=[LineItem(description="صنف", quantity=Decimal("2"), unit_price=Decimal("500.00"), line_total=Decimal("1000.00"))],
    )
    base.update(overrides)
    return Invoice(**base)


def codes(result):
    return {issue.code for issue in result}


def test_a_correct_invoice_has_no_issues():
    assert check(invoice(), today=TODAY) == []


def test_total_that_does_not_add_up_is_an_error():
    assert "total_mismatch" in codes(check(invoice(total=Decimal("1100.00")), today=TODAY))


def test_line_arithmetic_is_checked_per_item():
    broken = invoice(line_items=[LineItem(description="صنف", quantity=Decimal("2"), unit_price=Decimal("500.00"), line_total=Decimal("900.00"))])
    assert "line_arithmetic" in codes(check(broken, today=TODAY))


def test_subtotal_that_does_not_match_the_lines():
    assert "subtotal_mismatch" in codes(check(invoice(subtotal=Decimal("900.00")), today=TODAY))


def test_tax_that_does_not_match_the_rate():
    assert "tax_rate_mismatch" in codes(check(invoice(tax_amount=Decimal("100.00"), total=Decimal("1100.00")), today=TODAY))


def test_missing_vendor_tax_id_is_a_warning_not_an_error():
    issues = check(invoice(vendor_tax_id=None), today=TODAY)
    assert {issue.code for issue in issues} == {"missing_vendor_tax_id"}
    assert all(issue.severity == "warning" for issue in issues)


def test_future_date_is_an_error():
    assert "future_date" in codes(check(invoice(issue_date=date(2027, 1, 1)), today=TODAY))


def test_short_tax_number_is_flagged():
    assert "tax_id_length" in codes(check(invoice(vendor_tax_id="12345"), today=TODAY))


def test_missing_total_blocks_the_invoice():
    assert "missing_total" in codes(check(invoice(total=None), today=TODAY))
