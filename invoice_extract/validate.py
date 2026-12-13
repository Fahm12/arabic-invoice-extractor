"""Checks that decide whether an invoice is safe to book without a human.

The extractor can be wrong in ways that look plausible: a total that is off by
one line, a VAT amount computed on the wrong base, a tax number with eight digits
instead of nine. None of those throw an exception, so they are checked here and
reported as issues with a code a reviewer can search for.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from .schema import Invoice, Issue

TOLERANCE = Decimal("0.05")  # half a piastre, to absorb rounding in the source
TRN_DIGITS = 9
OLD_INVOICE_DAYS = 365 * 5


def _close(left: Decimal | None, right: Decimal | None) -> bool:
    if left is None or right is None:
        return False
    return abs(left - right) <= TOLERANCE


def check(invoice: Invoice, today: date | None = None) -> list[Issue]:
    """Every issue found in one invoice, most serious first."""
    today = today or date.today()
    issues: list[Issue] = []

    for field, code in (
        ("invoice_number", "missing_invoice_number"),
        ("issue_date", "missing_date"),
        ("total", "missing_total"),
    ):
        if getattr(invoice, field) in (None, ""):
            issues.append(Issue(code=code, field=field, message=f"{field} not found on the document", severity="error"))

    if not invoice.line_items:
        issues.append(
            Issue(code="no_line_items", field="line_items", message="no item rows were read", severity="warning")
        )
    if not invoice.vendor_tax_id:
        issues.append(
            Issue(
                code="missing_vendor_tax_id",
                field="vendor_tax_id",
                message="the supplier's tax registration number is not printed on the document",
                severity="warning",
            )
        )
    if not invoice.vendor_name:
        issues.append(Issue(code="missing_vendor", field="vendor_name", message="vendor name not found", severity="warning"))

    # Arithmetic, item by item.
    computed_total = Decimal("0")
    for item in invoice.line_items:
        if item.quantity is not None and item.unit_price is not None and item.line_total is not None:
            expected = item.quantity * item.unit_price
            if not _close(expected, item.line_total):
                issues.append(
                    Issue(
                        code="line_arithmetic",
                        field=f"line_items[{item.index}]",
                        message=f"{item.quantity} x {item.unit_price} = {expected}, document says {item.line_total}",
                    )
                )
        if item.line_total is not None:
            computed_total += item.line_total

    if invoice.line_items and invoice.subtotal is not None and not _close(computed_total, invoice.subtotal):
        issues.append(
            Issue(
                code="subtotal_mismatch",
                field="subtotal",
                message=f"line totals add to {computed_total}, subtotal says {invoice.subtotal}",
            )
        )

    if invoice.subtotal is not None and invoice.tax_amount is not None and invoice.total is not None:
        if not _close(invoice.subtotal + invoice.tax_amount, invoice.total):
            issues.append(
                Issue(
                    code="total_mismatch",
                    field="total",
                    message=(
                        f"subtotal {invoice.subtotal} + tax {invoice.tax_amount} = "
                        f"{invoice.subtotal + invoice.tax_amount}, total says {invoice.total}"
                    ),
                )
            )

    if invoice.subtotal is not None and invoice.tax_amount is not None and invoice.tax_rate:
        expected_tax = (invoice.subtotal * invoice.tax_rate / Decimal("100")).quantize(Decimal("0.01"))
        if not _close(expected_tax, invoice.tax_amount):
            issues.append(
                Issue(
                    code="tax_rate_mismatch",
                    field="tax_amount",
                    message=f"{invoice.tax_rate}% of {invoice.subtotal} is {expected_tax}, document says {invoice.tax_amount}",
                )
            )

    for field in ("vendor_tax_id", "customer_tax_id"):
        value = getattr(invoice, field)
        if value and len(value) != TRN_DIGITS:
            issues.append(
                Issue(
                    code="tax_id_length",
                    field=field,
                    message=f"{value} has {len(value)} digits, an Egyptian registration number has {TRN_DIGITS}",
                    severity="warning",
                )
            )

    if invoice.issue_date:
        if invoice.issue_date > today:
            issues.append(
                Issue(code="future_date", field="issue_date", message=f"{invoice.issue_date} is in the future", severity="error")
            )
        elif invoice.issue_date < today - timedelta(days=OLD_INVOICE_DAYS):
            issues.append(
                Issue(
                    code="old_invoice",
                    field="issue_date",
                    message=f"{invoice.issue_date} is more than five years old",
                    severity="warning",
                )
            )

    if invoice.total is not None and invoice.total <= 0:
        issues.append(Issue(code="non_positive_total", field="total", message=f"total is {invoice.total}"))

    return issues
