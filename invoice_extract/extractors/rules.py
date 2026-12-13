"""Deterministic extraction with labels and column positions.

This is the default extractor and the fallback when no model is configured. It
is boring on purpose: every field is found by a label the invoice itself prints
(``رقم الفاتورة``, ``الإجمالي المستحق``) and every number goes through one parser,
so a wrong value can be traced to one line of code.

What it cannot do is as important as what it can: a supplier who renames a label,
or a scan with a warped table, defeats it. That is the case the LLM extractor and
the validator exist for.
"""
from __future__ import annotations

import re
from decimal import Decimal

from ..normalize import COLUMN_SPLIT, clean, digits_only, fold, parse_amount, parse_date
from ..schema import Invoice, LineItem

# Most specific label first: "الإجمالي" alone would also match "الإجمالي قبل الضريبة".
TOTAL_LABELS = ("الإجمالي المستحق", "الإجمالي النهائي", "المجموع الكلي", "صافي الفاتورة", "Total Due", "Grand Total", "Total")
SUBTOTAL_LABELS = ("الإجمالي قبل الضريبة", "المجموع قبل الضريبة", "الإجمالي الفرعي", "Subtotal", "Sub Total")
TAX_AMOUNT_LABELS = (
    "مبلغ ضريبة القيمة المضافة",
    "قيمة الضريبة المضافة",
    "مبلغ الضريبة",
    "قيمة الضريبة",
    "ضريبة القيمة المضافة",
    "ضريبة المبيعات",
    "VAT Amount",
    "VAT",
)
TAX_RATE_LABELS = ("ضريبة القيمة المضافة", "VAT Rate", "VAT %")
NUMBER_LABELS = ("رقم الفاتورة", "رقم فاتورة", "رقم المستند", "Invoice No", "Invoice Number", "Invoice #")
DATE_LABELS = ("تاريخ الفاتورة", "تاريخ الإصدار", "التاريخ", "Invoice Date", "Date")
CUSTOMER_TAX_LABELS = ("الرقم الضريبي للعميل", "رقم تسجيل العميل", "Customer Tax ID", "Customer TRN")
CUSTOMER_LABELS = ("اسم العميل", "العميل", "Customer", "Bill To")
VENDOR_TAX_LABELS = ("رقم التسجيل الضريبي", "الرقم الضريبي", "Tax ID", "Tax Registration Number", "TRN")
VENDOR_LABELS = ("اسم المورد", "المورد", "البائع", "Vendor", "Seller", "From")

ITEM_HEADER_HINTS = ("الوصف", "الصنف", "البيان", "Description", "Item")
STOP_HINTS = TOTAL_LABELS + SUBTOTAL_LABELS + TAX_AMOUNT_LABELS

_SEPARATORS = re.compile(r"^\s*[:：\-–—|]\s*")


def _strip_separators(value: str) -> str:
    return _SEPARATORS.sub("", value or "").strip()


def _find_label_value(lines: list[str], labels: tuple[str, ...], exclude: tuple[str, ...] = ()) -> str | None:
    """Value printed next to a label, in either direction.

    An Arabic invoice lays the label out to the right of its value, so a text
    layer in reading order hands back ``INV-2026-0451 رقم الفاتورة``: the value
    comes first. Both arrangements are handled, with or without a colon.
    """
    for line in lines:
        folded_line = fold(line)
        if exclude and any(fold(skip) in folded_line for skip in exclude):
            continue
        for label in labels:
            if fold(label) not in folded_line:
                continue
            # "label: value" and "label value"
            match = re.match(re.escape(label) + r"\s*[:：]?\s*(.+)$", line)
            if match:
                value = _strip_separators(match.group(1).split("|")[0])
                if value and fold(value) != fold(label):
                    return value
            # "value label"
            match = re.search(r"^(.+?)\s*[:：]?\s*" + re.escape(label) + r"\s*$", line)
            if match:
                value = _strip_separators(match.group(1).split("|")[-1])
                if value:
                    return value
            cells = [cell for cell in COLUMN_SPLIT.split(line) if cell.strip()]
            if len(cells) > 1:
                candidate = cells[0] if fold(label) in fold(cells[-1]) else cells[-1]
                candidate = _strip_separators(candidate)
                if candidate and fold(candidate) != fold(label):
                    return candidate
    return None


def _find_amount(lines: list[str], labels: tuple[str, ...]) -> Decimal | None:
    for line in lines:
        folded_line = fold(line)
        if not any(fold(label) in folded_line for label in labels):
            continue
        # Percentages are rates, never amounts; drop them before reading numbers.
        without_rates = re.sub(r"\d+(?:[.,]\d+)?\s*%", " ", clean(line))
        # Take the last number on the line: labels sit on the left, amounts on the right.
        amounts = re.findall(r"[-+]?\d[\d.,]*\d|\d", without_rates)
        for candidate in reversed(amounts):
            value = parse_amount(candidate)
            if value is not None:
                return value
    return None


def _find_rate(lines: list[str]) -> Decimal | None:
    for line in lines:
        if not any(fold(label) in fold(line) for label in TAX_RATE_LABELS):
            continue
        match = re.search(r"(\d{1,2}(?:[.,]\d+)?)\s*%", clean(line))
        if match:
            return parse_amount(match.group(1))
    return None


def _find_currency(lines: list[str]) -> str:
    joined = " ".join(lines)
    folded = fold(joined)
    if "usd" in folded or "$" in joined or "دولار" in joined:
        return "USD"
    if "eur" in folded or "€" in joined or "يورو" in joined:
        return "EUR"
    if "sar" in folded or "ريال" in joined:
        return "SAR"
    if "usd" in folded:
        return "USD"
    return "EGP"


def _row_cells(line: str) -> list[str]:
    return [cell.strip() for cell in COLUMN_SPLIT.split(line) if cell.strip()]


_CURRENCY_NOISE = re.compile(r"(ج\.?م|جنيه|EGP|USD|SAR|EUR|\$|€|%)", re.IGNORECASE)


def _amount_cell(cell: str) -> Decimal | None:
    """A cell that is *only* a number, so a description containing 14 is not one."""
    text = _CURRENCY_NOISE.sub(" ", clean(cell)).strip()
    if not re.fullmatch(r"[-+]?\d[\d.,]*", text):
        return None
    return parse_amount(text)


def _clean_description(text: str) -> str:
    """Separate a model number that the text layer glued to the first word."""
    text = text.strip()
    match = re.match(r"^(\d{1,4})\s*(\D.+)$", text)
    if match:
        return f"{match.group(1)} {match.group(2).strip()}"
    return text


def _parse_item_row(line: str) -> LineItem | None:
    """A row of ``index | description | quantity | unit price | line total``.

    The table can arrive in either direction. An Arabic invoice lays the
    description on the right, so a reading-order dump gives
    ``line total | unit price | quantity | description``; an English one gives
    the numbers at the end. Both are accepted.
    """
    cells = _row_cells(line)
    if len(cells) < 4:
        return None

    # Numbers at the end: index, description, quantity, unit price, total.
    tail = list(cells)
    numbers: list[Decimal] = []
    while len(tail) > 1 and len(numbers) < 3:
        value = _amount_cell(tail[-1])
        if value is None:
            break
        numbers.insert(0, value)
        tail.pop()
    if len(numbers) == 3 and tail:
        index = int(tail[0]) if re.fullmatch(r"\d+", tail[0]) else None
        description = _clean_description(" ".join(tail[1:] if index is not None else tail))
        if len(description) >= 2:
            quantity, unit_price, line_total = numbers
            return LineItem(
                index=index,
                description=description,
                quantity=quantity,
                unit_price=unit_price,
                line_total=line_total,
            )

    # Numbers at the start: total, unit price, quantity, description.
    head = list(cells)
    leading: list[Decimal] = []
    while len(head) > 1 and len(leading) < 3:
        value = _amount_cell(head[0])
        if value is None:
            break
        leading.append(value)
        head.pop(0)
    if len(leading) == 3 and head:
        line_total, unit_price, quantity = leading
        description = _clean_description(" ".join(head))
        if len(description) >= 2:
            return LineItem(
                index=None,
                description=description,
                quantity=quantity,
                unit_price=unit_price,
                line_total=line_total,
            )
    return None


def _parse_items(lines: list[str]) -> list[LineItem]:
    start = 0
    for position, line in enumerate(lines):
        if any(fold(hint) in fold(line) for hint in ITEM_HEADER_HINTS):
            start = position + 1
            break
    items: list[LineItem] = []
    for line in lines[start:]:
        if any(fold(stop) in fold(line) for stop in STOP_HINTS):
            break
        item = _parse_item_row(line)
        if item:
            items.append(item)
    if items:
        return items
    # No header: accept any row that looks like an item, across the whole page.
    for line in lines:
        item = _parse_item_row(line)
        if item:
            items.append(item)
    return items


def _guess_vendor(lines: list[str]) -> str | None:
    labelled = _find_label_value(lines, VENDOR_LABELS)
    if labelled:
        return labelled
    for line in lines[:4]:
        folded = fold(line)
        if any(fold(hint) in folded for hint in ("فاتورة", "invoice", "tax")):
            continue
        if len(line) >= 4 and not re.match(r"^[\d\s.,|]+$", line):
            return line
    return None


def extract(lines: list[str], source_file: str | None = None) -> Invoice:
    """Extract one invoice from layout-preserved lines."""
    invoice = Invoice(
        invoice_number=_find_label_value(lines, NUMBER_LABELS),
        issue_date=parse_date(_find_label_value(lines, DATE_LABELS) or ""),
        vendor_name=_guess_vendor(lines),
        # "الرقم الضريبي" is a prefix of "الرقم الضريبي للعميل", so the customer's
        # line has to be excluded or it gets reported as the supplier's number.
        vendor_tax_id=digits_only(
            _find_label_value(lines, VENDOR_TAX_LABELS, exclude=CUSTOMER_TAX_LABELS) or ""
        )
        or None,
        customer_name=_find_label_value(lines, CUSTOMER_LABELS),
        customer_tax_id=digits_only(_find_label_value(lines, CUSTOMER_TAX_LABELS) or "") or None,
        currency=_find_currency(lines),
        subtotal=_find_amount(lines, SUBTOTAL_LABELS),
        tax_rate=_find_rate(lines),
        tax_amount=_find_amount(lines, TAX_AMOUNT_LABELS),
        total=_find_amount(lines, TOTAL_LABELS),
        line_items=_parse_items(lines),
        source_file=source_file,
        extractor="rules",
    )
    return invoice
