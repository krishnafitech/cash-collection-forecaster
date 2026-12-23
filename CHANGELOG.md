# Changelog

## 0.2.0

- Overdue open invoices are no longer all put on the as-of date. An invoice that is already later than its usual delay now takes its delay from the past payments that came later than it already is: the customer's own when there are enough, otherwise everyone's, otherwise one more week.
- Tested on 20 synthetic receivables books at 8 cut-off dates each. Version 0.1.0 forecast 1.78 times the cash that arrived in week 1. Version 0.2.0 forecasts 0.92 times. Mean error on overdue invoices falls from 20.3 to 14.2 days.
- The forecast CSV shows the new basis for each overdue invoice.
- Three new tests.

## 0.1.0

- First version.
