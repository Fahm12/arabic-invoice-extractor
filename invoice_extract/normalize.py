"""Text and number normalization for Arabic invoices.

Arabic invoices reach us in three shapes and all three have to end up as the
same string before a regex can touch them:

* **Presentation forms.** A PDF that was written with a shaping engine carries
  ``ﺷ`` (U+FE71 and friends) instead of ``ش``. Unicode normalisation form NFKC
  maps those back to the base letters.
* **Arabic-Indic digits.** ``١٢٣٤`` and the Arabic thousands separator ``٬``
  appear in invoices printed by Egyptian accounting systems.
* **Decoration.** Tatweel padding inside a word (``شــركة``) and diacritics,
  which accounting programs add to justify text in a table cell.

Everything here is pure and unit-tested, because a silent normalisation bug
shows up as a wrong number on an invoice, which is the worst possible failure.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

_TATWEEL = "\u0640"
_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u06d6-\u06ed]")
_ARABIC_INDIC = str.maketrans(
    {
        "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
        "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
        "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
        "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
        "٬": ",", "٫": ".", "،": ",",
    }
)
# (wrong, right) pairs produced by NFKC on Arabic ligatures.
_LIGATURE_ORDER = (("اإل", "الإ"), ("األ", "الأ"), ("اآل", "الآ"), ("اإل", "الإ"))

_CHAR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ة": "ه"})

# Separators an invoice uses between columns: pipes, commas, tabs, long runs of spaces.
COLUMN_SPLIT = re.compile(r"\s*[|]\s*|\t+|\s{3,}")


def clean(text: str) -> str:
    """NFKC, strip decoration, fold Arabic-Indic digits, collapse whitespace."""
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = _DIACRITICS.sub("", normalized).replace(_TATWEEL, "")
    # NFKC decomposes the lam-alef ligature with its two halves swapped
    # (الإجمالي arrives as اإلجمالي). Put them back before anything compares labels.
    for wrong, right in _LIGATURE_ORDER:
        normalized = normalized.replace(wrong, right)
    normalized = normalized.translate(_ARABIC_INDIC)
    # Bidi control marks: pdftotext wraps RTL runs in them.
    for mark in ("\u200e", "\u200f", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
                 "\u2066", "\u2067", "\u2068", "\u2069"):
        normalized = normalized.replace(mark, "")
    # Internal spacing is kept: it is the only column separator a
    # ``pdftotext -layout`` dump gives us.
    return normalized.strip()


def fold(text: str) -> str:
    """Case and spelling folded form, for matching labels only (never for values).

    Whitespace collapses here so a label still matches when the PDF spaced it
    differently from the string in the code.
    """
    return re.sub(r"\s+", " ", clean(text)).translate(_CHAR_FOLD).lower()


_ARABIC_RUN = re.compile(
    r"[\u0600-\u06ff\ufb50-\ufdff\ufe70-\ufeff]+"
    r"(?:\s+[\u0600-\u06ff\ufb50-\ufdff\ufe70-\ufeff]+)*"
)


def repair_visual_order(line: str) -> str:
    """Turn an Arabic run that arrives in visual order back into reading order.

    A PDF written with a shaping engine paints Arabic glyphs right to left, so
    the text layer holds the whole run reversed: ``ةينقتلل لينلا ةكرش`` where the
    document says ``شركة النيل للتقنية``. Reversing the run restores both the
    letters and the word order. Latin words and numbers are separate runs and
    are left alone.
    """
    return _ARABIC_RUN.sub(lambda match: match.group(0)[::-1], line)


def lines(text: str, repair: bool = True) -> list[str]:
    """Non-empty lines, cleaned, keeping their order."""
    out = []
    for raw in (text or "").splitlines():
        line = clean(raw)
        if not line:
            continue
        out.append(repair_visual_order(line) if repair else line)
    return out


def parse_amount(value: str) -> Decimal | None:
    """Parse ``1,234.50``, ``1 234,50``, ``١٢٣٤٫٥٠`` or ``1,234.50 ج.م``."""
    if value is None:
        return None
    text = clean(str(value))
    if not text:
        return None
    # Keep digits, separators and a leading sign; drop currency words.
    match = re.search(r"[-+]?\d[\d.,\s]*", text)
    if not match:
        return None
    number = match.group(0).strip().replace(" ", "")
    if "," in number and "." in number:
        # Whichever separator comes last is the decimal one.
        if number.rfind(",") > number.rfind("."):
            number = number.replace(".", "").replace(",", ".")
        else:
            number = number.replace(",", "")
    elif "," in number:
        head, _, tail = number.rpartition(",")
        number = number.replace(",", ".") if len(tail) <= 2 and head.count(",") == 0 else number.replace(",", "")
    try:
        return Decimal(number)
    except InvalidOperation:
        return None


_DATE_PATTERNS = (
    ("%Y-%m-%d", re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")),
    ("%d/%m/%Y", re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")),
    ("%d-%m-%Y", re.compile(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b")),
    ("%Y/%m/%d", re.compile(r"\b(\d{4})/(\d{1,2})/(\d{1,2})\b")),
)


def parse_date(value: str) -> date | None:
    """Parse the date formats Egyptian invoices actually use.

    Day-first is the convention here, so ``03/11/2026`` is 3 November, not
    March 11. A four-digit year at the front is treated as year-first.
    """
    if not value:
        return None
    text = clean(str(value))
    for order, pattern in _DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        parts = [int(part) for part in match.groups()]
        if order.startswith("%Y"):
            year, month, day = parts
        else:
            day, month, year = parts
        try:
            return date(year, month, day)
        except ValueError:
            continue
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


_WORD = re.compile(r"[^\w\u0600-\u06ff]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Folded word tokens, for comparing a name or a description loosely."""
    return [token for token in _WORD.split(fold(text)) if token]


def digits_only(value: str) -> str:
    """Keep digits only, for tax registration numbers."""
    return re.sub(r"\D", "", clean(value or ""))
