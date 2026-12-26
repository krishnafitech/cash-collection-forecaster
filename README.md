# cash-collection-forecaster

Forecasts when open customer invoices will be paid, based on how late each customer paid in the past, and rolls the result up into a weekly cash-in forecast.

It does not connect to any system. It reads a CSV file you prepare, for example from an accounts receivable export, and writes CSV files.

## What it computes

- For each customer: number of paid invoices, mean and median days paid after the due date (negative means paid early)
- For each open invoice: the expected pay date, which is the due date plus the customer's median delay
- Customers with fewer than 3 paid invoices use the median of all paid invoices instead (change with `--min-history`)
- An open invoice whose expected date is already before the as-of date is marked overdue. It will not pay on a date that has passed, so its delay is taken from the past payments that came later than it already is: the median of the customer's own later payments when there are at least 3 (the `--min-history` number), otherwise the median of everyone's later payments. If nothing in the history was ever that late, one more week is assumed. Version 0.1.0 put every overdue invoice on the as-of date, which loaded week 1 with cash that arrives over the following weeks.
- A weekly cash-in forecast from the as-of date (13 weeks by default, then a "later" bucket)
- A back-test: the last 20 percent of paid invoices by paid date are held out, the model is learned from the rest, and the mean absolute error in days is reported

## Install

```
pip install -e .
```

## Use

```
cashfc forecast examples/invoices.csv --as-of 2026-06-30 --out out
cashfc backtest examples/invoices.csv
```

`forecast` writes `out/customer_stats.csv`, `out/predictions.csv` and `out/weekly_forecast.csv`, and prints a one-line summary with the back-test error.

## Input file

Invoices CSV columns: `customer, invoice_id, invoice_date, due_date, amount, paid_date`

Dates are YYYY-MM-DD. Leave `paid_date` blank for open invoices.

The file in `examples/` is invented sample data.

## Tests

```
pip install pytest
pytest -q
```

## Limits

- Uses only past days late per customer. It does not know about disputes, credit holds, payment terms changes or seasonality.
- Partial payments, credit notes and currencies are not handled. Each invoice is paid in full or open.
- The back-test is a simple time split. A small history gives a noisy error figure.
- Treat the output as a starting point for a collections review, not a commitment.

## License

Copyright (c) 2026 krishnafitech. All rights reserved.

You may read this code and run it for your own learning and evaluation. You may not redistribute it, sell it or reuse it in other software without written permission. See [LICENSE](LICENSE).
