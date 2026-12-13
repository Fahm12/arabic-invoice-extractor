"""The whole path: PDF on disk, checked invoice out."""
from decimal import Decimal
from pathlib import Path

import pytest

from invoice_extract.pipeline import run, run_text
from invoice_extract.schema import Invoice

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_reads_a_real_pdf_end_to_end():
    result = run(SAMPLES / "invoice_001.pdf")
    invoice = result.invoice
    assert invoice.invoice_number == "INV-2026-0451"
    assert invoice.issue_date.isoformat() == "2026-11-03"
    assert invoice.vendor_name == "شركة النيل للتقنية"
    assert invoice.vendor_tax_id == "512345678"
    assert invoice.customer_name == "شركة الدلتا للتجارة"
    assert invoice.subtotal == Decimal("91250.00")
    assert invoice.tax_amount == Decimal("12775.00")
    assert invoice.total == Decimal("104025.00")
    assert len(invoice.line_items) == 2
    assert not result.needs_review
    assert result.text_chars > 100


def test_foreign_currency_is_detected():
    result = run(SAMPLES / "invoice_003.pdf")
    assert result.invoice.currency == "USD"


def test_a_broken_total_puts_the_invoice_in_review():
    result = run(SAMPLES / "invoice_004_bad_total.pdf")
    assert result.needs_review
    assert "total_mismatch" in {issue.code for issue in result.issues}


def test_a_broken_line_is_caught():
    result = run(SAMPLES / "invoice_005_bad_line.pdf")
    assert "line_arithmetic" in {issue.code for issue in result.issues}


def test_a_missing_tax_number_is_a_warning_not_a_block():
    result = run(SAMPLES / "invoice_006_no_trn.pdf")
    assert not result.needs_review
    assert "missing_vendor_tax_id" in {issue.code for issue in result.issues}


def test_text_input_takes_the_same_path():
    result = run_text("رقم الفاتورة INV-9\nالتاريخ 2026-11-03\nالإجمالي المستحق 1,140.00")
    assert result.invoice.invoice_number == "INV-9"
    assert result.invoice.total == Decimal("1140.00")


def test_missing_file_is_reported():
    with pytest.raises(FileNotFoundError):
        run(SAMPLES / "does_not_exist.pdf")


def test_llm_extractor_falls_back_when_no_model_is_configured():
    result = run(SAMPLES / "invoice_001.pdf", extractor="llm", llm=None)
    assert result.invoice.extractor == "rules"
    assert isinstance(result.invoice, Invoice)
