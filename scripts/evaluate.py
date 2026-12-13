"""Field-level accuracy on the sample invoices.

    python scripts/evaluate.py

Compares every extracted field against ``data/samples/ground_truth.json`` and
reports two things that matter for the job this tool does: how many fields come
out right, and whether the invoice that should be flagged for review is flagged.

Names and descriptions are compared by token overlap, not by exact string: the
PDF text layer mangles the lam-alef ligature (``لابتوب`` arrives as
``البتوب``), and scoring that as a miss would hide the fields that really fail.
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from invoice_extract.normalize import fold, tokenize
from invoice_extract.pipeline import run

SAMPLES = PROJECT_ROOT / "data" / "samples"
REPORTS = PROJECT_ROOT / "reports"

SCALAR_FIELDS = ("invoice_number", "issue_date", "vendor_tax_id", "customer_tax_id", "currency")
MONEY_FIELDS = ("subtotal", "tax_amount", "total")
TEXT_FIELDS = ("vendor_name", "customer_name")


def same_text(left: str | None, right: str | None, threshold: float = 0.7) -> bool:
    if not left or not right:
        return not left and not right
    a, b = set(tokenize(left)), set(tokenize(right))
    if not a or not b:
        return fold(left) == fold(right)
    return len(a & b) / len(a | b) >= threshold


def same_money(left: Decimal | None, right: str | None) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return left == Decimal(right)


def compare(result, truth: dict) -> dict:
    invoice = result.invoice
    row = {"file": truth["file"], "fields": {}, "items": {"expected": len(truth["line_items"]), "matched": 0}}

    for field in SCALAR_FIELDS:
        actual = getattr(invoice, field)
        actual = actual.isoformat() if hasattr(actual, "isoformat") else actual
        row["fields"][field] = str(actual or "") == str(truth[field] or "")

    for field in MONEY_FIELDS:
        row["fields"][field] = same_money(getattr(invoice, field), truth[field])

    for field in TEXT_FIELDS:
        row["fields"][field] = same_text(getattr(invoice, field), truth[field])

    for expected, actual in zip(truth["line_items"], invoice.line_items):
        matched = (
            same_text(actual.description, expected["description"], threshold=0.5)
            and same_money(actual.quantity, expected["quantity"])
            and same_money(actual.unit_price, expected["unit_price"])
            and same_money(actual.line_total, expected["line_total"])
        )
        row["items"]["matched"] += int(matched)

    row["review"] = {
        "expected": truth["expects_review"],
        "actual": result.needs_review,
        "correct": result.needs_review == truth["expects_review"],
    }
    row["issue_codes"] = sorted({issue.code for issue in result.issues})
    return row


def main() -> int:
    truth_rows = json.loads((SAMPLES / "ground_truth.json").read_text(encoding="utf-8"))
    rows = [compare(run(SAMPLES / truth["file"]), truth) for truth in truth_rows]

    fields = list(rows[0]["fields"].keys())
    print(f"{'field':<18}{'correct':<10}share")
    summary = {"files": len(rows), "fields": {}, "items": {}, "review": {}}
    for field in fields:
        correct = sum(row["fields"][field] for row in rows)
        summary["fields"][field] = {"correct": correct, "total": len(rows)}
        print(f"{field:<18}{correct}/{len(rows):<8}{correct / len(rows):.0%}")

    items_expected = sum(row["items"]["expected"] for row in rows)
    items_matched = sum(row["items"]["matched"] for row in rows)
    summary["items"] = {"matched": items_matched, "expected": items_expected}
    print(f"{'line items':<18}{items_matched}/{items_expected:<8}{items_matched / items_expected:.0%}")

    review_correct = sum(row["review"]["correct"] for row in rows)
    summary["review"] = {"correct": review_correct, "total": len(rows)}
    print(f"{'review decision':<18}{review_correct}/{len(rows):<8}{review_correct / len(rows):.0%}")

    print("\nper file:")
    for row in rows:
        flagged = "review" if row["review"]["actual"] else "clean"
        missed = [field for field, ok in row["fields"].items() if not ok]
        print(f"  {row['file']:<28}{flagged:<8}items {row['items']['matched']}/{row['items']['expected']}  missed: {', '.join(missed) or '-'}")

    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "eval_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwrote {REPORTS / 'eval_summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
