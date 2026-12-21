"""Forecast cash collection dates for open invoices."""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from .data import parse_date, read_invoices
from .model import backtest, learn, predict, weekly_rollup


def _write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        if not rows:
            f.write("")
            return
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cashfc", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("forecast", help="predict pay dates and a weekly cash-in forecast")
    f.add_argument("invoices")
    f.add_argument("--as-of", required=True, help="forecast start date, YYYY-MM-DD")
    f.add_argument("--weeks", type=int, default=13)
    f.add_argument("--min-history", type=int, default=3,
                   help="paid invoices a customer needs before its own median is used")
    f.add_argument("--out", default="out")
    b = sub.add_parser("backtest", help="error in days on the last 20 percent of paid invoices")
    b.add_argument("invoices")
    b.add_argument("--test-share", type=float, default=0.2)
    b.add_argument("--min-history", type=int, default=3)
    a = p.parse_args(argv)

    try:
        invoices = read_invoices(a.invoices)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    if a.cmd == "backtest":
        bt = backtest(invoices, a.test_share, a.min_history)
        print(f"train {bt.train_count}, test {bt.test_count}, mean absolute error days: {bt.mae_days}")
        return 0

    as_of = parse_date(a.as_of)
    try:
        model = learn(invoices, a.min_history)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    open_inv = [i for i in invoices if i.paid_date is None]
    preds = predict(model, open_inv, as_of)
    weekly = weekly_rollup(preds, as_of, a.weeks)
    bt = backtest(invoices, 0.2, a.min_history)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    _write_csv(out / "customer_stats.csv", [
        {"customer": s.customer, "paid_count": s.paid_count,
         "mean_days_late": round(s.mean_days_late, 2), "median_days_late": s.median_days_late,
         "used_for_forecast": "customer median" if s.paid_count >= a.min_history else "overall median"}
        for s in model.customers.values()])
    _write_csv(out / "predictions.csv", [
        {"customer": x.invoice.customer, "invoice_id": x.invoice.invoice_id,
         "due_date": x.invoice.due_date.isoformat(), "amount": x.invoice.amount,
         "assumed_days_late": x.days_late, "basis": x.basis,
         "expected_date": x.expected_date.isoformat(), "overdue_at_as_of": "yes" if x.overdue else "no"}
        for x in sorted(preds, key=lambda x: (x.expected_date, x.invoice.invoice_id))])
    _write_csv(out / "weekly_forecast.csv", weekly)
    total = round(sum(x.invoice.amount for x in preds), 2)
    print(f"{len(preds)} open invoices, {total} expected; overall median days late {model.overall_median}; "
          f"back-test MAE days {bt.mae_days} on {bt.test_count} invoices -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
