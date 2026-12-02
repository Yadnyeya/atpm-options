import numpy as np
import pandas as pd
import pytest

from backend.app.options import schedule as sch


def bdays(start, n):
    return pd.bdate_range(start, periods=n)


def test_days_every_n():
    cal = sch.rebalance_calendar(bdays("2021-01-04", 10), 3, "days")
    assert cal.dtype == bool
    assert cal.tolist() == [True, False, False, True, False, False, True, False, False, True]


def test_days_every_1_all_true():
    assert sch.rebalance_calendar(bdays("2021-01-04", 7), 1, "days").all()


def test_weeks_first_trading_day_of_week():
    d = bdays("2021-01-06", 15)          # Wed 2021-01-06 .. Tue 2021-01-26
    cal = sch.rebalance_calendar(d, 1, "weeks")
    assert d[cal].strftime("%Y-%m-%d").tolist() == ["2021-01-06", "2021-01-11", "2021-01-18", "2021-01-25"]


def test_weeks_every_2_counts_from_first_week():
    d = bdays("2021-01-06", 15)
    cal = sch.rebalance_calendar(d, 2, "weeks")
    assert d[cal].strftime("%Y-%m-%d").tolist() == ["2021-01-06", "2021-01-18"]


def test_weeks_holiday_monday_uses_tuesday():
    d = pd.DatetimeIndex(["2021-01-14", "2021-01-15", "2021-01-19", "2021-01-20"])   # Mon 18th missing
    assert sch.rebalance_calendar(d, 1, "weeks").tolist() == [True, False, True, False]


def test_months_every_n():
    d = bdays("2021-01-15", 100)
    cal = sch.rebalance_calendar(d, 2, "months")
    assert d[cal].strftime("%Y-%m-%d").tolist() == ["2021-01-15", "2021-03-01", "2021-05-03"]


def test_years():
    d = bdays("2020-12-28", 400)
    cal = sch.rebalance_calendar(d, 1, "years")
    assert d[cal].strftime("%Y-%m-%d").tolist() == ["2020-12-28", "2021-01-01", "2022-01-03"]


def test_first_date_always_true():
    for unit in ["days", "weeks", "months", "years"]:
        assert sch.rebalance_calendar(bdays("2021-03-17", 5), 7, unit)[0]


def test_empty_dates():
    assert sch.rebalance_calendar(pd.DatetimeIndex([]), 1, "days").shape == (0,)


def test_calendar_errors():
    with pytest.raises(ValueError, match="every_n must be at least 1"):
        sch.rebalance_calendar(bdays("2021-01-04", 3), 0, "days")
    with pytest.raises(ValueError, match="Unknown unit: hours"):
        sch.rebalance_calendar(bdays("2021-01-04", 3), 1, "hours")


def test_band_breached_strict():
    assert sch.band_breached(10.5, 10.0)
    assert sch.band_breached(-10.5, 10.0)
    assert not sch.band_breached(10.0, 10.0)


def test_hedge_trade_zero():
    assert sch.hedge_trade(37.0, "zero", 10.0) == -37.0
    assert sch.hedge_trade(-5.0, "zero", 10.0) == 5.0


def test_hedge_trade_band_edge():
    assert sch.hedge_trade(37.0, "band_edge", 10.0) == pytest.approx(-27.0)
    assert sch.hedge_trade(-25.0, "band_edge", 10.0) == pytest.approx(15.0)
    assert sch.hedge_trade(8.0, "band_edge", 10.0) == 0.0


@pytest.mark.parametrize("trigger,on_cal,net,exp", [
    ("schedule", True, 0.0, True), ("schedule", False, 99.0, False),
    ("band", True, 0.0, False), ("band", False, 99.0, True),
    ("either", True, 0.0, True), ("either", False, 99.0, True), ("either", False, 1.0, False),
])
def test_should_rebalance(trigger, on_cal, net, exp):
    assert sch.should_rebalance(5, on_cal, net, trigger, 10.0) is exp


def test_should_rebalance_day0_always():
    assert sch.should_rebalance(0, False, 0.0, "band", 10.0) is True


def test_should_rebalance_unknown_trigger():
    with pytest.raises(ValueError, match="Unknown trigger: never"):
        sch.should_rebalance(3, True, 0.0, "never", 10.0)
