"""Learn payment delays and forecast open invoices."""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from .data import Invoice


def whole_days(x: float) -> int:
    """Round to whole days, halves away from zero."""
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


@dataclass
class CustomerStats:
    customer: str
    paid_count: int
    mean_days_late: float
    median_days_late: float


@dataclass
class DelayModel:
    customers: dict[str, CustomerStats]
    overall_median: float
    min_history: int = 3
    history: dict[str, list[int]] = field(default_factory=dict)

    def delay_for(self, customer: str) -> tuple[float, str]:
        """Return (days late to assume, basis) for a customer."""
        s = self.customers.get(customer)
        if s is not None and s.paid_count >= self.min_history:
            return s.median_days_late, "customer median"
        return self.overall_median, "overall median"

    def remaining_delay_for(self, customer: str, already_late: int) -> tuple[float, str]:
        """Days late to assume for an invoice that is already this many days past due and still open.

        An open invoice that has passed its usual pay date will not pay on that date.
        Use the median of the past payments that came later than this, the customer's
        own if there are enough of them, otherwise everyone's. If nothing in the
        history was ever this late, assume one more week.
        """
        own = [d for d in self.history.get(customer, []) if d > already_late]
        if len(own) >= self.min_history:
            return statistics.median(own), "customer median of later payments"
        everyone = [d for ds in self.history.values() for d in ds if d > already_late]
        if everyone:
            return statistics.median(everyone), "overall median of later payments"
        return already_late + 7, "later than any past payment, one more week assumed"


def learn(invoices: list[Invoice], min_history: int = 3) -> DelayModel:
    """Learn mean and median days paid after due date from paid invoices."""
    by_cust: dict[str, list[int]] = defaultdict(list)
    for inv in invoices:
        if inv.days_late is not None:
            by_cust[inv.customer].append(inv.days_late)
    all_days = [d for ds in by_cust.values() for d in ds]
    if not all_days:
        raise ValueError("no paid invoices to learn from")
    stats = {
        c: CustomerStats(c, len(ds), statistics.fmean(ds), statistics.median(ds))
        for c, ds in sorted(by_cust.items())
    }
    return DelayModel(stats, statistics.median(all_days), min_history, {c: sorted(ds) for c, ds in by_cust.items()})


@dataclass
class Prediction:
    invoice: Invoice
    days_late: float
    basis: str
    expected_date: date
    overdue: bool


def predict(model: DelayModel, open_invoices: list[Invoice], as_of: date) -> list[Prediction]:
    """Predict a pay date for each open invoice.

    The expected date is the due date plus the learned delay, rounded to whole
    days. An invoice whose expected date is before the as-of date is marked
    overdue: it is already later than usual. Its delay is then taken from the
    past payments that came later than it already is (see remaining_delay_for),
    so overdue invoices are spread over the coming weeks, not all put on the
    as-of date.
    """
    preds = []
    for inv in open_invoices:
        days, basis = model.delay_for(inv.customer)
        expected = inv.due_date + timedelta(days=whole_days(days))
        overdue = expected < as_of
        if overdue:
            days, basis = model.remaining_delay_for(inv.customer, (as_of - inv.due_date).days)
            expected = inv.due_date + timedelta(days=whole_days(days))
        preds.append(Prediction(inv, days, basis, max(expected, as_of), overdue))
    return preds


def weekly_rollup(preds: list[Prediction], as_of: date, weeks: int = 13) -> list[dict]:
    """Sum expected cash-in by week from the as-of date. Later dates go in a final bucket."""
    rows = []
    for w in range(weeks):
        start = as_of + timedelta(days=7 * w)
        rows.append({"week": w + 1, "week_start": start.isoformat(),
                     "week_end": (start + timedelta(days=6)).isoformat(),
                     "invoices": 0, "amount": 0.0})
    later = {"week": "later", "week_start": (as_of + timedelta(days=7 * weeks)).isoformat(),
             "week_end": "", "invoices": 0, "amount": 0.0}
    for p in preds:
        idx = (p.expected_date - as_of).days // 7
        bucket = rows[idx] if idx < weeks else later
        bucket["invoices"] += 1
        bucket["amount"] += p.invoice.amount
    rows.append(later)
    for r in rows:
        r["amount"] = round(r["amount"], 2)
    return rows


@dataclass
class Backtest:
    train_count: int
    test_count: int
    mae_days: float | None


def backtest(invoices: list[Invoice], test_share: float = 0.2, min_history: int = 3) -> Backtest:
    """Hold out the last share of paid invoices by paid date and measure mean absolute error in days."""
    paid = sorted((i for i in invoices if i.paid_date is not None),
                  key=lambda i: (i.paid_date, i.invoice_id))
    n_test = max(1, round(len(paid) * test_share)) if len(paid) >= 2 else 0
    train, test = paid[: len(paid) - n_test], paid[len(paid) - n_test:]
    if not train or not test:
        return Backtest(len(train), len(test), None)
    model = learn(train, min_history)
    errors = []
    for inv in test:
        days, _ = model.delay_for(inv.customer)
        expected = inv.due_date + timedelta(days=whole_days(days))
        errors.append(abs((expected - inv.paid_date).days))
    return Backtest(len(train), len(test), round(statistics.fmean(errors), 2))
