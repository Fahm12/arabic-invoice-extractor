"""One document in, one checked invoice out."""
from __future__ import annotations

from pathlib import Path

from .extractors import rules
from .pdf import DocumentText, extract_text
from .schema import ExtractionResult, Invoice
from .validate import check


def run(
    path: str | Path,
    extractor: str = "rules",
    llm=None,
    today=None,
) -> ExtractionResult:
    """Read a PDF and return the invoice plus its issues.

    ``extractor="llm"`` needs an object with a ``extract(text) -> Invoice``
    method (see ``extractors/llm.py``). Without one, the rule extractor runs and
    the result says so in ``invoice.extractor``.
    """
    path = Path(path)
    document: DocumentText = extract_text(path)
    return run_on_text(document, source_file=path.name, extractor=extractor, llm=llm, today=today)


def run_on_text(document: DocumentText, source_file: str | None = None, extractor: str = "rules", llm=None, today=None) -> ExtractionResult:
    if extractor == "llm" and llm is not None:
        invoice = llm.extract(document.text)
        invoice.extractor = "llm"
    else:
        invoice = rules.extract(document.lines, source_file=source_file)
    invoice.source_file = invoice.source_file or source_file
    issues = check(invoice, today=today)
    return ExtractionResult(
        invoice=invoice,
        issues=issues,
        needs_review=any(issue.severity == "error" for issue in issues),
        text_chars=len(document.text),
    )


def run_text(text: str, source_file: str | None = None, extractor: str = "rules", llm=None, today=None) -> ExtractionResult:
    """Same pipeline for text that never was a PDF (pasted invoice, email body)."""
    from .pdf import PageText

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    document = DocumentText(pages=[PageText(number=1, lines=lines)], method="text")
    return run_on_text(document, source_file=source_file, extractor=extractor, llm=llm, today=today)


def to_excel(result: ExtractionResult, path: str | Path) -> Path:
    from .excel import write_workbook

    return write_workbook(result, path)
