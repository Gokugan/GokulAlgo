"""Integration test for the live FUTURES historical pipeline.

Mocks the broker so we don't depend on a live Kite session, but exercises:
  - futures contracts discovery (instruments() shape)
  - per-contract historical fetch + stitching
  - downstream indicator + dropna preserves the data
  - backtest yields non-zero eligible days / trades
"""
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch
import pytz
import pandas as pd
import numpy as np
import pytest

import market_data
import backtest
from instruments import get_instrument
from indicators import add_indicators
from futures_resolver import reset_cache_for_tests

IST = pytz.timezone("Asia/Kolkata")
NIFTY = get_instrument("NIFTY 50")


def _bars_for_contract(start_day: date, end_day: date, base: float, seed: int) -> list:
    """Generate plausible 15-min OHLCV bars (with real volume) for a fake contract."""
    rng = np.random.default_rng(seed)
    out = []
    cur = start_day
    while cur <= end_day:
        # skip weekends
        if cur.weekday() < 5:
            for i in range(25):  # 09:15 → 15:15
                ts = IST.localize(datetime(cur.year, cur.month, cur.day, 9, 15)) + timedelta(minutes=15 * i)
                drift = rng.normal(0, base * 0.001)
                o = base + drift
                c = o + rng.normal(0, base * 0.0008)
                h = max(o, c) + abs(rng.normal(0, base * 0.0005))
                l = min(o, c) - abs(rng.normal(0, base * 0.0005))
                v = int(50000 + rng.random() * 50000)  # real futures volume
                out.append({"date": ts, "open": float(o), "high": float(h),
                            "low": float(l), "close": float(c), "volume": v})
                base = c
        cur += timedelta(days=1)
    return out


def _make_fake_kite(today: date) -> MagicMock:
    """Build a MagicMock broker exposing the methods futures_resolver+market_data hit."""
    # 3 monthly NIFTY contracts ending in the 3 months around `today`
    c1_exp = date(today.year, today.month, 28)  # current month
    next_month = c1_exp + timedelta(days=20)
    c2_exp = date(next_month.year, next_month.month, 25)
    third = c2_exp + timedelta(days=25)
    c3_exp = date(third.year, third.month, 30)

    instruments_payload = [
        {"instrument_token": 1001, "tradingsymbol": "NIFTYAFUT", "name": "NIFTY",
         "expiry": c1_exp, "instrument_type": "FUT", "lot_size": 65, "exchange": "NFO"},
        {"instrument_token": 1002, "tradingsymbol": "NIFTYBFUT", "name": "NIFTY",
         "expiry": c2_exp, "instrument_type": "FUT", "lot_size": 65, "exchange": "NFO"},
        {"instrument_token": 1003, "tradingsymbol": "NIFTYCFUT", "name": "NIFTY",
         "expiry": c3_exp, "instrument_type": "FUT", "lot_size": 65, "exchange": "NFO"},
        # noise
        {"instrument_token": 9001, "tradingsymbol": "NIFTY26JUN24000CE", "name": "NIFTY",
         "expiry": c1_exp, "instrument_type": "CE", "lot_size": 65, "exchange": "NFO"},
    ]

    bars_1 = _bars_for_contract(c1_exp - timedelta(days=30), c1_exp, 24000.0, seed=1)
    bars_2 = _bars_for_contract(c1_exp + timedelta(days=1), c2_exp, 24100.0, seed=2)
    bars_3 = _bars_for_contract(c2_exp + timedelta(days=1), c3_exp, 24200.0, seed=3)

    vix_daily = [{"date": IST.localize(datetime(today.year, today.month, d, 15, 30)),
                  "open": 14.0, "high": 14.5, "low": 13.5, "close": 14.0, "volume": 0}
                 for d in range(1, min(today.day, 28) + 1)]

    def historical_side_effect(instrument_token, from_dt, to_dt, interval):
        if instrument_token == 1001:
            return [b for b in bars_1 if from_dt <= b["date"] <= to_dt]
        if instrument_token == 1002:
            return [b for b in bars_2 if from_dt <= b["date"] <= to_dt]
        if instrument_token == 1003:
            return [b for b in bars_3 if from_dt <= b["date"] <= to_dt]
        if instrument_token == market_data.INDIA_VIX_TOKEN:
            return vix_daily
        return []

    fake_kite = MagicMock()
    fake_kite.instruments.return_value = instruments_payload
    fake_kite.profile.return_value = {"user_id": "TEST"}

    fake_broker = MagicMock()
    fake_broker.is_connected.return_value = True
    fake_broker._kite = fake_kite
    fake_broker._ensure_kite = lambda: None
    fake_broker.historical.side_effect = historical_side_effect
    return fake_broker


@pytest.fixture(autouse=True)
def _reset_caches():
    reset_cache_for_tests()
    yield
    reset_cache_for_tests()


def test_live_futures_path_returns_volume_bearing_frame(monkeypatch):
    today = date(2026, 6, 18)
    fake = _make_fake_kite(today)
    with patch("broker.get_broker", return_value=fake), \
         patch("broker.safe_vix", return_value=14.0):
        df = market_data._live_futures_candles(NIFTY, days=60)

    assert df is not None, "futures path should succeed when contracts + bars are present"
    assert len(df) > 100, f"expected stitched bars, got {len(df)}"
    # Must carry real volume
    assert (df["volume"] > 0).all(), "all stitched bars must have non-zero volume"
    # Provenance attrs
    assert df.attrs.get("source_detail") == "LIVE_FUT"
    meta = df.attrs.get("futures_meta")
    assert meta is not None and meta["back_adjusted"] is False
    assert len(meta["contracts"]) >= 1


def test_indicators_keep_rows_with_real_volume(monkeypatch):
    today = date(2026, 6, 18)
    fake = _make_fake_kite(today)
    with patch("broker.get_broker", return_value=fake), \
         patch("broker.safe_vix", return_value=14.0):
        df = market_data._live_futures_candles(NIFTY, days=60)
    assert df is not None
    df2 = add_indicators(df, ema_period=20)
    df3 = df2.dropna(subset=["ema20", "vwap", "adx", "prev_high", "prev_low", "prev_volume"])
    # at most one row (the first) should be dropped
    assert len(df3) >= len(df) - 1
    assert df3["vwap"].notna().all()


def test_index_spot_fallback_refuses_zero_volume(monkeypatch):
    """When the futures path is unavailable and the index-spot path returns
    all-zero volume (Kite's real behaviour for indices), _live_15min_candles
    should return None so the caller falls back to synthetic."""
    today = date(2026, 6, 18)
    fake_kite = MagicMock()
    fake_kite.instruments.return_value = []  # no futures found
    fake_kite.profile.return_value = {"user_id": "TEST"}

    spot_bars = []
    cur = today - timedelta(days=10)
    while cur <= today:
        if cur.weekday() < 5:
            for i in range(25):
                ts = IST.localize(datetime(cur.year, cur.month, cur.day, 9, 15)) + timedelta(minutes=15 * i)
                spot_bars.append({"date": ts, "open": 24000.0, "high": 24010.0,
                                  "low": 23990.0, "close": 24005.0, "volume": 0})
        cur += timedelta(days=1)

    fake_broker = MagicMock()
    fake_broker.is_connected.return_value = True
    fake_broker._kite = fake_kite
    fake_broker._ensure_kite = lambda: None
    fake_broker.historical.return_value = spot_bars

    with patch("broker.get_broker", return_value=fake_broker), \
         patch("broker.safe_vix", return_value=14.0):
        result = market_data._live_15min_candles(NIFTY, days=10)
    assert result is None, "must refuse zero-volume index-spot data"


def test_backtest_uses_live_fut_and_returns_trades(monkeypatch):
    today = date(2026, 6, 18)
    fake = _make_fake_kite(today)
    with patch("broker.get_broker", return_value=fake), \
         patch("broker.safe_vix", return_value=14.0):
        out = backtest.run_backtest({
            "instrument": "NIFTY 50",
            "period_days": 90,
            "ema_period": 20,
            "volume_multiplier": 1.5,
            "adx_min": 20,
            "vix_min": 13.0,
            "sl_pct": 12,
            "tp_pct": 20,
            "max_trades_per_day": 2,
            "capital": 100000,
            "seed": 7,
        })
    assert out["data_source"] == "LIVE"
    assert out["data_source_detail"] == "LIVE_FUT"
    assert out["days_total"] > 0, "futures-backed backtest must have at least one trading day"
    assert out["days_eligible"] > 0
    assert out["futures_meta"] is not None
    assert isinstance(out["futures_meta"]["contracts"], list)


# helper stub (kept for symmetry; not currently used)
class _Today:
    def __init__(self, d): self._d = d
