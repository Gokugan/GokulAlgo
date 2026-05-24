"""Technical indicators implemented with pandas/numpy (no pandas-ta dep)."""
from __future__ import annotations
import numpy as np
import pandas as pd


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def vwap(df: pd.DataFrame) -> pd.Series:
    """Intraday VWAP, resets each trading day. Expects columns: high, low, close, volume.
    DataFrame index must be a DatetimeIndex.
    """
    typical = (df["high"] + df["low"] + df["close"]) / 3.0
    pv = typical * df["volume"]
    day = df.index.normalize() if isinstance(df.index, pd.DatetimeIndex) else pd.Series([0] * len(df))
    grouped_pv = pv.groupby(day).cumsum()
    grouped_vol = df["volume"].groupby(day).cumsum().replace(0, np.nan)
    return grouped_pv / grouped_vol


def adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Standard ADX. Expects columns: high, low, close."""
    high = df["high"]
    low = df["low"]
    close = df["close"]

    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = ((up_move > down_move) & (up_move > 0)).astype(float) * up_move.clip(lower=0)
    minus_dm = ((down_move > up_move) & (down_move > 0)).astype(float) * down_move.clip(lower=0)

    tr = pd.concat([
        (high - low).abs(),
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs(),
    ], axis=1).max(axis=1)

    atr = tr.ewm(alpha=1 / period, adjust=False).mean()
    plus_di = 100 * (plus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr.replace(0, np.nan))

    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx_val = dx.ewm(alpha=1 / period, adjust=False).mean()
    return adx_val.fillna(0)


def add_indicators(df: pd.DataFrame, ema_period: int = 20, adx_period: int = 14) -> pd.DataFrame:
    out = df.copy()
    out["ema20"] = ema(out["close"], ema_period)
    out["vwap"] = vwap(out)
    out["adx"] = adx(out, adx_period)
    out["prev_high"] = out["high"].shift(1)
    out["prev_low"] = out["low"].shift(1)
    out["prev_volume"] = out["volume"].shift(1)
    out["volume_ratio"] = out["volume"] / out["prev_volume"].replace(0, np.nan)
    return out
