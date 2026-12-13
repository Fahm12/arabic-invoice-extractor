"""The workbook a bookkeeper actually opens."""
from pathlib import Path

from openpyxl import load_workbook

from invoice_extract.pipeline import run, to_excel

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_workbook_has_the_three_sheets_and_the_numbers(tmp_path):
    result = run(SAMPLES / "invoice_001.pdf")
    path = to_excel(result, tmp_path / "invoice.xlsx")
    assert path.exists()
    workbook = load_workbook(path)
    assert workbook.sheetnames == ["الفاتورة", "البنود", "الفحص"]

    header = workbook["الفاتورة"]
    values = {header.cell(row=row, column=1).value: header.cell(row=row, column=2).value for row in range(4, 20)}
    assert values["رقم الفاتورة"] == "INV-2026-0451"
    assert values["الإجمالي المستحق"] == 104025.0
    assert header.sheet_view.rightToLeft is True

    items = workbook["البنود"]
    assert items.max_row == 3  # header plus two items
    assert items.cell(row=2, column=5).value == 65000


def test_checks_sheet_lists_the_problem_for_a_bad_invoice(tmp_path):
    result = run(SAMPLES / "invoice_004_bad_total.pdf")
    workbook = load_workbook(to_excel(result, tmp_path / "bad.xlsx"))
    checks = workbook["الفحص"]
    codes = [checks.cell(row=row, column=2).value for row in range(2, checks.max_row + 1)]
    assert "total_mismatch" in codes


def test_clean_invoice_says_so(tmp_path):
    result = run(SAMPLES / "invoice_001.pdf")
    workbook = load_workbook(to_excel(result, tmp_path / "clean.xlsx"))
    checks = workbook["الفحص"]
    assert checks.cell(row=2, column=1).value.startswith("لا توجد ملاحظات")
