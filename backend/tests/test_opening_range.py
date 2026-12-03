"""Tests for the real opening range (09:15 + N minutes) as breakout reference."""
import pandas as pd
import pytest
import pytz
from datetime import datetime, timedelta, time

from indicators import add_opening_range
from strategy import evaluate_row

IST = pytz.timezone("Asia/Kolkata")


def _day_frame(opens_at=24000.0, day=datetime(2026, 12, 2)):
    """One synthetic trading day, 25 x 15-min candles from 09:15."""
    rows = []
    base = IST.localize(datetime.combine(day.date(), time(9, 15)))
    price = opens_at
    for i in range(25):
        ts = base + timedelta(minutes=15 * i)
        rows.append({
            "ts": ts, "open": price, "high": price + 8, "low": price - 8,
            "close": price + 2, "volume": 1000 + i * 10, "vix": 14.0,
            "regime": "trending", "date": ts.date().isoformat(),
        })
        price += 2
    df = pd.DataFrame(rows).set_index(pd.DatetimeIndex(pd.DataFrame(rows)["ts"]))
    return df


class TestAddOpeningRange:
    def test_range_hidden_until_complete(self):
        df = add_opening_range(_day_frame(), minutes=15)
        first = df.iloc[0]  # the 09:15 candle - range still forming
        assert pd.isna(first["or_high"]) and pd.isna(first["or_low"])

    def test_range_equals_first_candle_when_15min(self):
        df = add_opening_range(_day_frame(), minutes=15)
        later = df.iloc[1]  # 09:30 candle
        first = df.iloc[0]
        assert later["or_high"] == pytest.approx(first["high"])
        assert later["or_low"] == pytest.approx(first["low"])

    def test_30min_range_uses_two_candles(self):
        df = add_opening_range(_day_frame(), minutes=30)
        at_0945 = df.iloc[2]
        expected_high = max(df.iloc[0]["high"], df.iloc[1]["high"])
        expected_low = min(df.iloc[0]["low"], df.iloc[1]["low"])
        assert at_0945["or_high"] == pytest.approx(expected_high)
        assert at_0945["or_low"] == pytest.approx(expected_low)
        # 09:30 candle still inside a 30-min range
        assert pd.isna(df.iloc[1]["or_high"])

    def test_each_day_gets_its_own_range(self):
        d1 = _day_frame(day=datetime(2026, 12, 2))
        d2 = _day_frame(opens_at=25000.0, day=datetime(2026, 12, 3))
        df = add_opening_range(pd.concat([d1, d2]), minutes=15)
        assert df.iloc[1]["or_high"] == pytest.approx(d1.iloc[0]["high"])
        day2_rows = df.loc[df.index.normalize() == df.index.normalize()[-1]]
        assert day2_rows.iloc[1]["or_high"] == pytest.approx(d2.iloc[0]["high"])


def _row(close, **kw):
    base = {
        "close": close, "vwap": close - 5, "ema20": close - 5, "adx": 30.0,
        "volume": 3000.0,
    }
    base.update(kw)
    return pd.Series(base)


_PREV = pd.Series({"high": 100.0, "low": 90.0, "volume": 1000.0})
_CFG = {"volume_multiplier": 1.5, "adx_min": 20, "vix_min": 13.0}


class TestEvaluateRowOpeningRange:
    def test_prev_candle_reference_when_or_disabled(self):
        row = _row(101.0, or_high=500.0, or_low=1.0)  # OR present but disabled
        signal, reasons = evaluate_row(row, _PREV, _CFG, vix=14.0)
        assert signal == "CE"
        assert reasons[0]["name"] == "ORB breakout up"

    def test_opening_range_reference_when_enabled(self):
        cfg = {**_CFG, "use_opening_range": True}
        # close 101 breaks prev high (100) but NOT the opening range high (110)
        row = _row(101.0, or_high=110.0, or_low=95.0)
        signal, reasons = evaluate_row(row, _PREV, cfg, vix=14.0)
        assert signal is None
        assert reasons[0]["name"] == "Opening range breakout"
        assert reasons[0]["pass"] is False

    def test_opening_range_breakout_fires(self):
        cfg = {**_CFG, "use_opening_range": True}
        row = _row(111.0, or_high=110.0, or_low=95.0)
        signal, reasons = evaluate_row(row, _PREV, cfg, vix=14.0)
        assert signal == "CE"
        assert reasons[0]["name"] == "Opening range breakout"

    def test_opening_range_breakdown_fires(self):
        cfg = {**_CFG, "use_opening_range": True}
        row = _row(94.0, vwap=99.0, ema20=99.0, or_high=110.0, or_low=95.0)
        signal, reasons = evaluate_row(row, _PREV, cfg, vix=14.0)
        assert signal == "PE"
        assert reasons[0]["name"] == "Opening range breakdown"

    def test_nan_or_falls_back_to_prev_candle(self):
        cfg = {**_CFG, "use_opening_range": True}
        row = _row(101.0, or_high=float("nan"), or_low=float("nan"))
        signal, reasons = evaluate_row(row, _PREV, cfg, vix=14.0)
        assert signal == "CE"
        assert reasons[0]["name"] == "ORB breakout up"
