"""Read a PDF into lines that keep their columns and their reading order.

Two things break a naive text dump of an Arabic invoice:

* **Layout.** A plain dump flattens the item table, so the description, the
  quantity and the price arrive in one string with unpredictable spacing. Both
  readers here keep the columns: ``pdftotext -layout`` does it natively, and the
  PyMuPDF fallback rebuilds lines from word positions and inserts a separator
  where the horizontal gap is wide.
* **Direction.** Arabic glyphs are painted right to left, so the text layer often
  holds the whole run reversed (``ةينقتلل لينلا ةكرش``). :func:`choose_order`
  decides per document whether the repair helps, by counting how many known
  labels it recognises in each version, so a file that is already in reading
  order is never mangled.

Scanned invoices have no text layer. :func:`extract_text` falls back to OCR when
Tesseract and an Arabic pack are installed, and says so plainly when they are
not, instead of returning an empty string that looks like a clean file.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .normalize import clean, lines as clean_lines, repair_visual_order

GAP = 14.0  # points; wider than this between two words means a new column

# Labels used only to decide whether a document's text layer is reversed.
PROBE_LABELS = (
    "رقم الفاتورة",
    "التاريخ",
    "الإجمالي المستحق",
    "الإجمالي قبل الضريبة",
    "اسم العميل",
    "ضريبة القيمة المضافة",
    "الوصف",
    "الكمية",
)


@dataclass
class PageText:
    number: int
    lines: list[str] = field(default_factory=list)


@dataclass
class DocumentText:
    pages: list[PageText]
    method: str  # "text-layer" | "ocr" | "ocr-unavailable: ..."

    @property
    def lines(self) -> list[str]:
        out: list[str] = []
        for page in self.pages:
            out.extend(page.lines)
        return out

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _poppler_lines(path: Path) -> list[str] | None:
    """``pdftotext -layout`` keeps columns and is the best reader for invoices."""
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
            capture_output=True,
            check=True,
            timeout=60,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return None
    text = result.stdout.decode("utf-8", "replace")
    return text.splitlines()


def _pymupdf_lines(path: Path) -> list[str]:
    import fitz  # pymupdf

    document = fitz.open(path)
    out: list[str] = []
    for page in document:
        words = page.get_text("words")
        rows: dict[int, list[tuple[float, float, str]]] = {}
        for x0, y0, x1, _y1, word, *_rest in words:
            rows.setdefault(round(y0 / 3) * 3, []).append((x0, x1, word))
        for key in sorted(rows):
            parts: list[str] = []
            previous_end: float | None = None
            for x0, x1, word in sorted(rows[key]):
                if previous_end is not None and x0 - previous_end > GAP:
                    parts.append("|")
                parts.append(word)
                previous_end = x1
            line = " ".join(parts).strip()
            if line:
                out.append(line)
    return out


def _probe_score(lines: list[str]) -> int:
    joined = "\n".join(lines)
    return sum(1 for label in PROBE_LABELS if label in joined)


def choose_order(raw_lines: list[str]) -> tuple[list[str], str]:
    """Return the lines in reading order, and which way won.

    The repair runs *before* Unicode normalisation on purpose. A reversed run
    still holds its lam-alef ligatures as single glyphs, so reversing them keeps
    them whole; normalise first and the ligature is split into two letters that
    then land in the wrong order (``للأجهزة`` becomes ``لألجهزة``).
    """
    as_is = [clean(line) for line in raw_lines if clean(line)]
    repaired = [clean(repair_visual_order(line)) for line in raw_lines if clean(line)]
    if _probe_score(repaired) > _probe_score(as_is):
        return repaired, "repaired"
    return as_is, "as-is"


def _ocr_lines(path: Path) -> tuple[list[str], str]:
    try:
        import fitz
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
    except ImportError:
        return [], "ocr-unavailable: install pytesseract, Pillow and an Arabic Tesseract pack"
    try:
        document = fitz.open(path)
        out: list[str] = []
        for page in document:
            pixmap = page.get_pixmap(dpi=300)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            text = pytesseract.image_to_string(image, lang="ara+eng")
            out.extend(line.strip() for line in text.splitlines() if line.strip())
        return out, "ocr"
    except Exception as exc:  # noqa: BLE001 - surfaced to the caller, never swallowed
        return [], f"ocr-failed: {exc}"


def extract_text(path: str | Path) -> DocumentText:
    """Text-layer lines in reading order, with an OCR fallback for scans."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)

    raw = _poppler_lines(path)
    if raw is None:
        raw = _pymupdf_lines(path)
    ordered, _mode = choose_order(raw)
    if len(" ".join(ordered)) >= 40:
        return DocumentText(pages=[PageText(number=1, lines=ordered)], method="text-layer")

    ocr_lines, method = _ocr_lines(path)
    if not ocr_lines:
        return DocumentText(pages=[PageText(number=1, lines=ordered)], method=method)
    return DocumentText(pages=[PageText(number=1, lines=clean_lines("\n".join(ocr_lines)))], method=method)


def from_text(text: str) -> DocumentText:
    """Wrap text that never was a PDF (pasted invoice, email body, a test fixture)."""
    ordered, _mode = choose_order(text.splitlines())
    return DocumentText(pages=[PageText(number=1, lines=ordered)], method="text")
