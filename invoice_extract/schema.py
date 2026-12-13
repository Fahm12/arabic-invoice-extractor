"""The data model every extractor has to produce.

Both the rule extractor and the LLM extractor return an :class:`Invoice`, so the
validator, the Excel writer and the API never need to know which one ran. Fields
are optional because a real invoice can be missing a tax number; missing is a
finding for the validator, not a crash.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    """One invoice line."""

    index: int | None = None
    description: str = ""
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None


class Invoice(BaseModel):
    """Everything the pipeline reads off one document."""

    invoice_number: str | None = None
    issue_date: date | None = None
    vendor_name: str | None = None
    vendor_tax_id: str | None = None
    customer_name: str | None = None
    customer_tax_id: str | None = None
    currency: str = "EGP"
    subtotal: Decimal | None = None
    tax_rate: Decimal | None = None
    tax_amount: Decimal | None = None
    total: Decimal | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    source_file: str | None = None
    extractor: Literal["rules", "llm"] = "rules"


class Issue(BaseModel):
    """One thing a human should look at before the invoice is booked."""

    code: str
    field: str
    message: str
    severity: Literal["error", "warning"] = "error"


class ExtractionResult(BaseModel):
    """An invoice plus the outcome of checking it."""

    invoice: Invoice
    issues: list[Issue] = Field(default_factory=list)
    needs_review: bool = False
    text_chars: int = 0

    @property
    def errors(self) -> list[Issue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    def summary(self) -> str:
        state = "needs review" if self.needs_review else "clean"
        return (
            f"{self.invoice.invoice_number or 'no number'} | "
            f"{self.invoice.total if self.invoice.total is not None else 'no total'} "
            f"{self.invoice.currency} | {len(self.invoice.line_items)} lines | {state}"
        )
