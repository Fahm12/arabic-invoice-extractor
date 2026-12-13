"""The parsing layer, where a silent bug becomes a wrong number on an invoice."""
from decimal import Decimal

import pytest

from invoice_extract.normalize import (
    clean,
    digits_only,
    parse_amount,
    parse_date,
    repair_visual_order,
)


def test_clean_maps_presentation_forms_back_to_letters():
    # Shaped glyphs, as a PDF text layer stores them.
    assert clean("ﺷﺮﻛﺔ") == "شركة"


def test_clean_folds_arabic_indic_digits_and_separators():
    assert clean("١٢٣٤٫٥٠") == "1234.50"


def test_clean_strips_bidi_marks_from_pdftotext():
    assert clean("\u202bشركة\u202c") == "شركة"


def test_clean_repairs_the_lam_alef_order_that_nfkc_breaks():
    assert clean("اإلجمالي") == "الإجمالي"


def test_repair_visual_order_reverses_a_run_but_not_numbers():
    assert repair_visual_order("ةينقتلل لينلا ةكرش") == "شركة النيل للتقنية"
    assert repair_visual_order("INV-2026-0451 ةروتافلا مقر") == "INV-2026-0451 رقم الفاتورة"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1,234.50", Decimal("1234.50")),
        ("١٢٣٤٫٥٠", Decimal("1234.50")),
        ("91 250,00", Decimal("91250.00")),
        ("104,025.00 ج.م", Decimal("104025.00")),
        ("no digits", None),
        ("", None),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [("2026-11-03", "2026-11-03"), ("03/11/2026", "2026-11-03"), ("2026/11/03", "2026-11-03"), ("nope", None)],
)
def test_parse_date(raw, expected):
    parsed = parse_date(raw)
    assert (parsed.isoformat() if parsed else None) == expected


def test_digits_only_strips_separators():
    assert digits_only("512-345-678") == "512345678"
