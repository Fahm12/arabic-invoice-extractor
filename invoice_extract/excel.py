"""Write a checked invoice to a workbook an accountant can open and trust.

Three sheets, in the order a bookkeeper reads them: the invoice header, the
items, and the checks. The checks sheet is the point of the tool: it shows what
passed and what did not, so a wrong invoice is visible instead of plausible.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .schema import ExtractionResult

HEADER_FILL = PatternFill("solid", fgColor="1F3B57")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
LABEL_FONT = Font(bold=True)
ERROR_FILL = PatternFill("solid", fgColor="F8D7DA")
WARN_FILL = PatternFill("solid", fgColor="FFF3CD")
OK_FILL = PatternFill("solid", fgColor="D4EDDA")
THIN = Side(style="thin", color="D0D0D0")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
MONEY = '#,##0.00'

FIELD_LABELS = [
    ("رقم الفاتورة", "invoice_number"),
    ("تاريخ الفاتورة", "issue_date"),
    ("المورد", "vendor_name"),
    ("رقم التسجيل الضريبي للمورد", "vendor_tax_id"),
    ("العميل", "customer_name"),
    ("الرقم الضريبي للعميل", "customer_tax_id"),
    ("العملة", "currency"),
    ("الإجمالي قبل الضريبة", "subtotal"),
    ("نسبة الضريبة %", "tax_rate"),
    ("مبلغ الضريبة", "tax_amount"),
    ("الإجمالي المستحق", "total"),
    ("الملف", "source_file"),
    ("طريقة الاستخراج", "extractor"),
]


def _money(column: int, row: int) -> None:
    from openpyxl.cell.cell import Cell

    cell: Cell = Cell
    del cell


def write_workbook(result: ExtractionResult, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    invoice = result.invoice
    workbook = Workbook()

    header = workbook.active
    header.title = "الفاتورة"
    header.sheet_view.rightToLeft = True
    header["A1"] = "بيانات الفاتورة"
    header["A1"].font = Font(bold=True, size=14)
    header["A2"] = f"الحالة: {'تحتاج مراجعة' if result.needs_review else 'سليمة'}"
    header["A2"].font = LABEL_FONT
    header["A2"].fill = ERROR_FILL if result.needs_review else OK_FILL
    row = 4
    for label, attribute in FIELD_LABELS:
        value = getattr(invoice, attribute, None)
        if isinstance(value, date):
            value = value.isoformat()
        header.cell(row=row, column=1, value=label).font = LABEL_FONT
        cell = header.cell(row=row, column=2, value=value if value is not None else "")
        if attribute in {"subtotal", "tax_amount", "total"} and value is not None:
            cell.number_format = MONEY
        header.cell(row=row, column=1).border = BORDER
        cell.border = BORDER
        row += 1
    header.column_dimensions["A"].width = 30
    header.column_dimensions["B"].width = 42

    items = workbook.create_sheet("البنود")
    items.sheet_view.rightToLeft = True
    titles = ["#", "الوصف", "الكمية", "سعر الوحدة", "الإجمالي"]
    for column, title in enumerate(titles, start=1):
        cell = items.cell(row=1, column=column, value=title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
        cell.border = BORDER
    for offset, item in enumerate(invoice.line_items, start=2):
        values = [item.index, item.description, item.quantity, item.unit_price, item.line_total]
        for column, value in enumerate(values, start=1):
            cell = items.cell(row=offset, column=column, value=value if value is not None else "")
            cell.border = BORDER
            if column in (3, 4, 5):
                cell.number_format = MONEY if column != 3 else "0.###"
                cell.alignment = Alignment(horizontal="left")
    items.freeze_panes = "A2"
    for column, width in enumerate([6, 46, 10, 14, 14], start=1):
        items.column_dimensions[get_column_letter(column)].width = width

    checks = workbook.create_sheet("الفحص")
    checks.sheet_view.rightToLeft = True
    for column, title in enumerate(["#", "الفحص", "الحقل", "التفاصيل", "الحالة"], start=1):
        cell = checks.cell(row=1, column=column, value=title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = BORDER
    if result.issues:
        for offset, issue in enumerate(result.issues, start=2):
            values = [offset - 1, issue.code, issue.field, issue.message, "خطأ" if issue.severity == "error" else "تحذير"]
            for column, value in enumerate(values, start=1):
                cell = checks.cell(row=offset, column=column, value=value)
                cell.border = BORDER
                cell.fill = ERROR_FILL if issue.severity == "error" else WARN_FILL
    else:
        cell = checks.cell(row=2, column=1, value="لا توجد ملاحظات: الأرقام متطابقة والبيانات المطلوبة موجودة")
        cell.fill = OK_FILL
    for column, width in enumerate([6, 26, 22, 60, 10], start=1):
        checks.column_dimensions[get_column_letter(column)].width = width
    checks.freeze_panes = "A2"

    workbook.save(path)
    return path
