"""Read the invoices CSV."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

COLUMNS = ["customer", "invoice_id", "invoice_date", "due_date", "amount", "paid_date"]


@dataclass(frozen=True)
class Invoice:
    customer: str
    invoice_id: str
    invoice_date: date
    due_date: date
    amount: float
    paid_date: date | None

    @property
    def days_late(self) -> int | None:
        """Days paid after the due date (negative when paid early)."""
        if self.paid_date is None:
            return None
        return (self.paid_date - self.due_date).days


def parse_date(text: str) -> date:
    return date.fromisoformat(text.strip())


def read_invoices(path: str | Path) -> list[Invoice]:
    """Read invoices. Raises ValueError with the row number on bad data."""
    out: list[Invoice] = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
        for n, r in enumerate(reader, start=2):
            try:
                paid = (r["paid_date"] or "").strip()
                out.append(Invoice(
                    customer=r["customer"].strip(),
                    invoice_id=r["invoice_id"].strip(),
                    invoice_date=parse_date(r["invoice_date"]),
                    due_date=parse_date(r["due_date"]),
                    amount=float(r["amount"]),
                    paid_date=parse_date(paid) if paid else None,
                ))
            except (ValueError, AttributeError) as e:
                raise ValueError(f"row {n}: {e}") from None
    return out
