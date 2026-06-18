"""Synthetic 15-minute OHLCV generator calibrated per instrument."""
from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, time
import pytz

from instruments import InstrumentConfig

IST = pytz.timezone("Asia/Kolkata")


def _trading_days(start: datetime, end: datetime) -> list[datetime]:
    days = []
    cur = start
    while cur.date() <= end.date():
        if cur.weekday() < 5:  # Mon-Fri
            days.append(cur)
        cur += timedelta(days=1)
    return days


def _intraday_candles(day: datetime) -> list[datetime]:
    """Generate 15-min candle starts from 09:15 to 15:15 IST."""
    base = IST.localize(datetime.combine(day.date(), time(9, 15)))
    out = []
    for i in range(0, 25):  # 09:15 .. 15:15 inclusive (25 candles of 15 min)
        out.append(base + timedelta(minutes=15 * i))
    return out


def generate_underlying(cfg: InstrumentConfig, days: int, seed: int | None = None,
                        anchor_price: float | None = None) -> pd.DataFrame:
    """Generate synthetic 15-min OHLCV for the underlying index.
    Day-regime split: 60% trending, 25% sideways, 15% high_vix.

    Args:
        anchor_price: if provided, the walk starts from this price instead of
                      the (potentially stale) cfg.base_price. Use the latest
                      live/cached spot to keep the simulation grounded.
    """
    rng = np.random.default_rng(seed if seed is not None else 42)
    today = datetime.now(IST).replace(hour=9, minute=15, second=0, microsecond=0)
    start = today - timedelta(days=days)
    trading = _trading_days(start, today)

    rows = []
    price = float(anchor_price) if (anchor_price and anchor_price > 0) else cfg.base_price
    for d in trading:
        # pick regime
        r = rng.random()
        if r < 0.60:
            regime = "trending"
            drift = rng.choice([-1, 1]) * cfg.daily_range_pct * 0.4
            vol = cfg.daily_range_pct * 0.0025
            vix = rng.uniform(13.5, 16.5)
        elif r < 0.85:
            regime = "sideways"
            drift = 0.0
            vol = cfg.daily_range_pct * 0.0015
            vix = rng.uniform(11.0, 13.5)
        else:
            regime = "high_vix"
            drift = rng.choice([-1, 1]) * cfg.daily_range_pct * 0.6
            vol = cfg.daily_range_pct * 0.0045
            vix = rng.uniform(17.0, 24.0)

        candles = _intraday_candles(d)
        day_open = price * (1 + rng.normal(0, 0.0008))
        cur = day_open
        for i, ts in enumerate(candles):
            step = rng.normal(drift / len(candles), vol)
            new = max(1.0, cur * (1 + step))
            o = cur
            c = new
            h = max(o, c) * (1 + abs(rng.normal(0, vol / 2)))
            lo = min(o, c) * (1 - abs(rng.normal(0, vol / 2)))
            v = int(max(50, rng.normal(1500, 600)))
            # add a volume bump near 9:30-11:30 to seed signals
            if 1 <= i <= 9:
                v = int(v * rng.uniform(1.2, 2.2))
            rows.append({
                "ts": ts,
                "open": round(o, 2),
                "high": round(h, 2),
                "low": round(lo, 2),
                "close": round(c, 2),
                "volume": v,
                "vix": round(vix, 2),
                "regime": regime,
                "date": ts.date().isoformat(),
            })
            cur = c
        price = cur

    df = pd.DataFrame(rows)
    df = df.set_index(pd.DatetimeIndex(df["ts"]))
    return df


def option_premium_from_underlying(spot_series: pd.Series, strike: int, opt_type: str, vix: float = 14.0) -> pd.Series:
    """Crude intrinsic + small extrinsic premium for backtest. Good enough for SL/TP simulation."""
    intrinsic = (spot_series - strike).clip(lower=0) if opt_type == "CE" else (strike - spot_series).clip(lower=0)
    # extrinsic decays toward end of day; use a fixed proxy proportional to vix
    extrinsic = max(20.0, vix * 6.0)
    return (intrinsic + extrinsic).round(2)
