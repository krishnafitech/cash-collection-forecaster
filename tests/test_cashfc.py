import csv
from datetime import date

import pytest

from cashfc.cli import main
from cashfc.data import Invoice
from cashfc.model import backtest, learn, predict, weekly_rollup
from pathlib import Path

EX = Path(__file__).resolve().parents[1] / "examples"


def inv(cust, iid, due, paid=None, amount=100.0):
    d = date.fromisoformat(due)
    return Invoice(cust, iid, d, d, amount, date.fromisoformat(paid) if paid else None)


def test_customer_mean_and_median():
    m = learn([inv("A", "1", "2026-01-01", "2026-01-03"),
               inv("A", "2", "2026-01-01", "2026-01-05"),
               inv("A", "3", "2026-01-01", "2026-01-12")])
    s = m.customers["A"]
    assert s.paid_count == 3 and s.median_days_late == 4 and s.mean_days_late == pytest.approx(17 / 3)
    assert m.delay_for("A") == (4, "customer median")


def test_fallback_to_overall_median_below_min_history():
    rows = [inv("A", str(i), "2026-01-01", f"2026-01-{10 + i:02d}") for i in range(3)]
    rows += [inv("B", "b1", "2026-01-01", "2026-03-01")]
    m = learn(rows)
    days, basis = m.delay_for("B")
    assert basis == "overall median" and days == m.overall_median
    assert m.delay_for("unknown")[1] == "overall median"


def test_no_paid_invoices_raises():
    with pytest.raises(ValueError):
        learn([inv("A", "1", "2026-01-01")])


def paid_after(cust, iid, due, days):
    d = date.fromisoformat(due)
    return Invoice(cust, iid, d, d, 100.0, date.fromordinal(d.toordinal() + days))


def test_overdue_later_than_any_past_payment_gets_one_more_week():
    m = learn([inv("A", str(i), "2026-01-01", "2026-01-06") for i in range(3)])
    p = predict(m, [inv("A", "x", "2026-01-01")], date(2026, 6, 30))[0]
    assert p.overdue and p.expected_date == date(2026, 7, 7)
    assert p.basis == "later than any past payment, one more week assumed"
    q = predict(m, [inv("A", "y", "2026-07-10")], date(2026, 6, 30))[0]
    assert not q.overdue and q.expected_date == date(2026, 7, 15)


def test_overdue_uses_median_of_later_payments():
    # Version 0.1.0 put this invoice on the as-of date, 2026-06-20.
    m = learn([paid_after("A", str(i), "2026-01-01", d) for i, d in enumerate([5, 6, 7, 20, 30, 40])])
    p = predict(m, [inv("A", "x", "2026-06-01")], date(2026, 6, 20))[0]
    assert p.overdue and p.basis == "customer median of later payments"
    assert p.days_late == 30 and p.expected_date == date(2026, 7, 1)


def test_overdue_falls_back_to_everyone_when_customer_has_few_later_payments():
    hist = [paid_after("A", f"a{i}", "2026-01-01", d) for i, d in enumerate([2, 3, 4, 25])]
    hist += [paid_after("B", f"b{i}", "2026-01-01", d) for i, d in enumerate([10, 22, 28, 34])]
    m = learn(hist)
    p = predict(m, [inv("A", "x", "2026-06-01")], date(2026, 6, 21))[0]     # 20 days late
    assert p.basis == "overall median of later payments"
    assert p.days_late == 26.5 and p.expected_date == date(2026, 6, 28)     # median of 22, 25, 28, 34


def test_weekly_rollup_buckets_and_later():
    m = learn([inv("A", str(i), "2026-01-01", "2026-01-01") for i in range(3)])
    preds = predict(m, [inv("A", "w1", "2026-07-06", amount=10), inv("A", "w2", "2026-07-07", amount=5),
                        inv("A", "far", "2026-12-31", amount=7)], date(2026, 6, 30))
    rows = weekly_rollup(preds, date(2026, 6, 30), weeks=4)
    assert rows[0]["amount"] == 10 and rows[1]["amount"] == 5
    assert rows[-1]["week"] == "later" and rows[-1]["amount"] == 7
    assert sum(r["amount"] for r in rows) == 22


def test_backtest_uses_last_paid_invoices():
    rows = [inv("A", str(i), "2026-01-01", f"2026-01-{1 + i:02d}") for i in range(1, 11)]
    bt = backtest(rows)
    assert bt.train_count == 8 and bt.test_count == 2 and bt.mae_days is not None
    assert backtest([inv("A", "1", "2026-01-01", "2026-01-02")]).mae_days is None


def test_cli_end_to_end(tmp_path, capsys):
    rc = main(["forecast", str(EX / "invoices.csv"), "--as-of", "2026-06-30", "--out", str(tmp_path)])
    assert rc == 0
    with open(tmp_path / "predictions.csv", newline="") as f:
        preds = list(csv.DictReader(f))
    assert preds and all(r["expected_date"] >= "2026-06-30" for r in preds)
    fir = [r for r in preds if r["customer"] == "Fir Tech"]
    assert fir and fir[0]["basis"] == "overall median"
    with open(tmp_path / "weekly_forecast.csv", newline="") as f:
        weekly = list(csv.DictReader(f))
    assert len(weekly) == 14
    assert sum(float(r["amount"]) for r in weekly) == pytest.approx(sum(float(r["amount"]) for r in preds))
    assert "back-test MAE days" in capsys.readouterr().out


def test_bad_csv_returns_error(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("customer,invoice_id\nA,1\n")
    assert main(["backtest", str(bad)]) == 1


def test_whole_days_rounds_halves_away_from_zero():
    from cashfc.model import whole_days
    assert [whole_days(x) for x in (2.5, 3.5, -1.5, 0.4)] == [3, 4, -2, 0]
