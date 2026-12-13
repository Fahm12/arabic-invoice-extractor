"""Command line: one invoice, or a folder of them.

    python -m invoice_extract.cli data/samples/invoice_001.pdf
    python -m invoice_extract.cli data/samples/invoice_001.pdf --excel out.xlsx
    python -m invoice_extract.cli data/samples/ --out-dir reports/
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .pipeline import run, to_excel
from .schema import ExtractionResult


def describe(result: ExtractionResult) -> str:
    invoice = result.invoice
    lines = [
        f"{'file':<28}{invoice.source_file or '-'}",
        f"{'extractor':<28}{invoice.extractor}",
        f"{'invoice number':<28}{invoice.invoice_number or '-'}",
        f"{'date':<28}{invoice.issue_date or '-'}",
        f"{'vendor':<28}{invoice.vendor_name or '-'}",
        f"{'vendor tax id':<28}{invoice.vendor_tax_id or '-'}",
        f"{'customer':<28}{invoice.customer_name or '-'}",
        f"{'subtotal':<28}{invoice.subtotal if invoice.subtotal is not None else '-'}",
        f"{'tax':<28}{invoice.tax_amount if invoice.tax_amount is not None else '-'}",
        f"{'total':<28}{invoice.total if invoice.total is not None else '-'} {invoice.currency}",
        f"{'line items':<28}{len(invoice.line_items)}",
        f"{'status':<28}{'NEEDS REVIEW' if result.needs_review else 'clean'}",
    ]
    for issue in result.issues:
        lines.append(f"  [{issue.severity}] {issue.code} ({issue.field}): {issue.message}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract Arabic invoices to validated JSON or Excel.")
    parser.add_argument("path", help="a PDF file or a directory of PDFs")
    parser.add_argument("--excel", help="write one workbook to this path")
    parser.add_argument("--out-dir", help="write one workbook per invoice into this directory")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    parser.add_argument("--extractor", default="rules", choices=["rules", "llm"])
    args = parser.parse_args(argv)

    target = Path(args.path)
    paths = sorted(target.glob("*.pdf")) if target.is_dir() else [target]
    if not paths:
        print(f"no PDFs found in {target}", file=sys.stderr)
        return 2

    llm = None
    if args.extractor == "llm":
        from .extractors.llm import LLMExtractor, OllamaProvider, OpenAIProvider

        import os

        llm = (
            LLMExtractor(OpenAIProvider(os.environ["OPENAI_API_KEY"]))
            if os.environ.get("OPENAI_API_KEY")
            else LLMExtractor(OllamaProvider())
        )

    exit_code = 0
    for path in paths:
        result = run(path, extractor=args.extractor, llm=llm)
        if args.json:
            print(result.model_dump_json(indent=2))
        else:
            print(describe(result))
            print()
        if args.excel and len(paths) == 1:
            print(f"wrote {to_excel(result, args.excel)}")
        if args.out_dir:
            name = f"{(result.invoice.invoice_number or path.stem)}.xlsx"
            print(f"wrote {to_excel(result, Path(args.out_dir) / name)}")
        if result.needs_review:
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
