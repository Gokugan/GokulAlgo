"""Institutional-grade analytics for backtest results.

All functions are pure-numpy / pandas. Inputs are well-typed arrays so they
can be reused by walk-forward and Monte-Carlo modules later.
"""
from __future__ import annotations
from typing import List, Dict, Optional, Tuple
import numpy as np
import pandas as pd

# 252 Indian trading days per year, but use 250 for cleaner math
TRADING_DAYS_PER_YEAR = 250
RISK_FREE_RATE = 0.06  # 6% Indian risk-free benchmark


# ---------- core risk-adjusted ratios ----------

def sharpe_ratio(daily_returns: List[float], rf: float = RISK_FREE_RATE) -> float:
    if not daily_returns or len(daily_returns) < 2:
        return 0.0
    r = np.asarray(daily_returns, dtype=float)
    excess = r - rf / TRADING_DAYS_PER_YEAR
    sd = excess.std(ddof=1)
    if sd == 0:
        return 0.0
    return float(excess.mean() / sd * np.sqrt(TRADING_DAYS_PER_YEAR))


def sortino_ratio(daily_returns: List[float], rf: float = RISK_FREE_RATE) -> float:
    if not daily_returns or len(daily_returns) < 2:
        return 0.0
    r = np.asarray(daily_returns, dtype=float)
    excess = r - rf / TRADING_DAYS_PER_YEAR
    downside = excess[excess < 0]
    if len(downside) == 0:
        return 0.0
    dd_dev = np.sqrt(np.mean(downside ** 2))
    if dd_dev == 0:
        return 0.0
    return float(excess.mean() / dd_dev * np.sqrt(TRADING_DAYS_PER_YEAR))


def calmar_ratio(net_return_pct: float, max_dd_pct: float) -> float:
    if max_dd_pct <= 0:
        return 0.0
    return float(net_return_pct / max_dd_pct)


def recovery_factor(net_profit: float, max_dd_abs: float) -> float:
    if max_dd_abs <= 0:
        return 0.0
    return float(net_profit / max_dd_abs)


# ---------- drawdown analysis ----------

def drawdown_series(equity: List[float]) -> List[float]:
    if not equity:
        return []
    e = np.asarray(equity, dtype=float)
    peak = np.maximum.accumulate(e)
    dd = (peak - e) / np.where(peak > 0, peak, 1) * 100.0
    return [-round(float(v), 4) for v in dd]  # negative numbers for visual


def max_dd_duration_days(equity: List[float]) -> int:
    """Longest consecutive run where equity sits below a prior peak."""
    if not equity:
        return 0
    e = np.asarray(equity, dtype=float)
    peak = np.maximum.accumulate(e)
    under = e < peak
    longest = 0
    cur = 0
    for u in under:
        if u:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0
    return int(longest)


def avg_dd_duration_days(equity: List[float]) -> float:
    """Average length of drawdown spells."""
    if not equity:
        return 0.0
    e = np.asarray(equity, dtype=float)
    peak = np.maximum.accumulate(e)
    under = e < peak
    spells = []
    cur = 0
    for u in under:
        if u:
            cur += 1
        else:
            if cur > 0:
                spells.append(cur)
            cur = 0
    if cur > 0:
        spells.append(cur)
    return float(np.mean(spells)) if spells else 0.0


def drawdown_waterfall(equity: List[float], top_n: int = 6) -> List[Dict]:
    """Return the N largest distinct drawdowns with peak/trough indices."""
    if not equity:
        return []
    e = np.asarray(equity, dtype=float)
    peak_val = e[0]
    peak_idx = 0
    spells = []
    cur_trough_val = e[0]
    cur_trough_idx = 0
    in_dd = False
    for i in range(1, len(e)):
        if e[i] >= peak_val:
            if in_dd:
                # close previous spell
                dd_pct = (peak_val - cur_trough_val) / peak_val * 100.0
                spells.append({
                    "peak_idx": peak_idx,
                    "trough_idx": cur_trough_idx,
                    "recovered_idx": i,
                    "dd_pct": round(dd_pct, 3),
                    "duration": i - peak_idx,
                })
                in_dd = False
            peak_val = e[i]
            peak_idx = i
            cur_trough_val = e[i]
            cur_trough_idx = i
        else:
            in_dd = True
            if e[i] < cur_trough_val:
                cur_trough_val = e[i]
                cur_trough_idx = i
    if in_dd:
        dd_pct = (peak_val - cur_trough_val) / peak_val * 100.0
        spells.append({
            "peak_idx": peak_idx,
            "trough_idx": cur_trough_idx,
            "recovered_idx": None,
            "dd_pct": round(dd_pct, 3),
            "duration": len(e) - peak_idx,
        })
    spells.sort(key=lambda s: s["dd_pct"], reverse=True)
    return spells[:top_n]


# ---------- exposure / rolling ----------

def exposure_pct(in_position_days: int, total_days: int) -> float:
    if total_days <= 0:
        return 0.0
    return float(in_position_days / total_days * 100.0)


def rolling_sharpe(daily_returns: List[float], window: int = 30) -> List[Dict]:
    """Returns list of {idx, value} for rolling annualised Sharpe."""
    if not daily_returns:
        return []
    s = pd.Series(daily_returns, dtype=float)
    rf_d = RISK_FREE_RATE / TRADING_DAYS_PER_YEAR
    excess = s - rf_d
    roll = excess.rolling(window)
    mean = roll.mean()
    sd = roll.std(ddof=1)
    sharpe = (mean / sd.replace(0, np.nan)) * np.sqrt(TRADING_DAYS_PER_YEAR)
    out = []
    for i, v in enumerate(sharpe.tolist()):
        if v is None or np.isnan(v):
            continue
        out.append({"idx": i, "value": round(float(v), 3)})
    return out


def rolling_volatility(daily_returns: List[float], window: int = 20) -> List[Dict]:
    if not daily_returns:
        return []
    s = pd.Series(daily_returns, dtype=float)
    vol = s.rolling(window).std(ddof=1) * np.sqrt(TRADING_DAYS_PER_YEAR) * 100
    out = []
    for i, v in enumerate(vol.tolist()):
        if v is None or np.isnan(v):
            continue
        out.append({"idx": i, "value": round(float(v), 3)})
    return out


# ---------- distribution ----------

def skewness(x: List[float]) -> float:
    if not x or len(x) < 3:
        return 0.0
    s = pd.Series(x, dtype=float)
    return float(s.skew())


def kurtosis(x: List[float]) -> float:
    if not x or len(x) < 4:
        return 0.0
    s = pd.Series(x, dtype=float)
    return float(s.kurt())


# ---------- benchmark ----------

def benchmark_curve(prices_by_day: List[float], capital: float) -> List[float]:
    """Buy-and-hold the underlying with full capital at day 0."""
    if not prices_by_day:
        return []
    p0 = prices_by_day[0]
    if p0 == 0:
        return [capital] * len(prices_by_day)
    return [round(capital * (p / p0), 2) for p in prices_by_day]


# ---------- equity & return helpers ----------

def daily_returns_from_equity(equity: List[float]) -> List[float]:
    if len(equity) < 2:
        return []
    e = np.asarray(equity, dtype=float)
    rets = np.diff(e) / np.where(e[:-1] != 0, e[:-1], 1)
    return [float(round(r, 6)) for r in rets]


def cagr(start: float, end: float, days: int) -> float:
    if start <= 0 or days <= 0:
        return 0.0
    years = days / TRADING_DAYS_PER_YEAR
    if years <= 0:
        return 0.0
    return float((end / start) ** (1 / years) - 1) * 100.0
