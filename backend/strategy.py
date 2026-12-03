"""ORB strategy engine: signal computation against live or synthetic data."""
from __future__ import annotations
from datetime import datetime, time
from typing import Optional
import pandas as pd
import pytz

from instruments import InstrumentConfig, atm_strike, next_expiry_for, option_symbol, format_expiry
from indicators import add_indicators, add_opening_range
from synthetic import generate_underlying

IST = pytz.timezone("Asia/Kolkata")


def _in_entry_window(now: datetime, start_hhmm: str, end_hhmm: str) -> bool:
    h1, m1 = [int(x) for x in start_hhmm.split(":")]
    h2, m2 = [int(x) for x in end_hhmm.split(":")]
    t = now.timetz()
    return time(h1, m1, tzinfo=t.tzinfo) <= t <= time(h2, m2, tzinfo=t.tzinfo)


def evaluate_row(row: pd.Series, prev: pd.Series, cfg_dict: dict, vix: float) -> tuple[Optional[str], list[dict]]:
    """Apply the 6 ORB filters to one candle.
    Returns (signal, reasons[]).
    Each reason: { name, pass: bool, detail }
    """
    ema_p = cfg_dict.get("ema_period", 20)  # noqa: F841 - reserved for future per-call EMA override
    _ = ema_p
    vol_mult = cfg_dict.get("volume_multiplier", 1.5)
    adx_min = cfg_dict.get("adx_min", 20)
    vix_min = cfg_dict.get("vix_min", 13.0)

    close = float(row["close"])
    vwap_v = float(row["vwap"])
    ema_v = float(row["ema20"])
    adx_v = float(row["adx"])
    prev_vol = float(prev["volume"]) if prev["volume"] else 1.0
    cur_vol = float(row["volume"])
    vol_ratio = cur_vol / prev_vol if prev_vol else 0

    # Breakout reference: the real opening range (09:15 + opening_range_minutes)
    # when enabled and available; otherwise the previous candle's high/low.
    use_or = bool(cfg_dict.get("use_opening_range", False))
    or_high = row.get("or_high")
    or_low = row.get("or_low")
    have_or = use_or and or_high is not None and or_low is not None \
        and not pd.isna(or_high) and not pd.isna(or_low)
    if have_or:
        ref_high, ref_low = float(or_high), float(or_low)
        bull_break_name = "Opening range breakout"
        bear_break_name = "Opening range breakdown"
        bull_break_detail = f"close {close:.2f} > or_high {ref_high:.2f}"
        bear_break_detail = f"close {close:.2f} < or_low {ref_low:.2f}"
    else:
        ref_high, ref_low = float(prev["high"]), float(prev["low"])
        bull_break_name = "ORB breakout up"
        bear_break_name = "ORB breakdown"
        bull_break_detail = f"close {close:.2f} > prev_high {ref_high:.2f}"
        bear_break_detail = f"close {close:.2f} < prev_low {ref_low:.2f}"

    bull_reasons = [
        {"name": bull_break_name, "pass": close > ref_high, "detail": bull_break_detail},
        {"name": "Above VWAP", "pass": close > vwap_v, "detail": f"close {close:.2f} > vwap {vwap_v:.2f}"},
        {"name": "Above EMA20", "pass": close > ema_v, "detail": f"close {close:.2f} > ema {ema_v:.2f}"},
        {"name": f"Volume > {vol_mult}x prev", "pass": vol_ratio > vol_mult, "detail": f"ratio {vol_ratio:.2f}"},
        {"name": f"ADX > {adx_min}", "pass": adx_v > adx_min, "detail": f"adx {adx_v:.2f}"},
        {"name": f"VIX > {vix_min}", "pass": vix > vix_min, "detail": f"vix {vix:.2f}"},
    ]
    bear_reasons = [
        {"name": bear_break_name, "pass": close < ref_low, "detail": bear_break_detail},
        {"name": "Below VWAP", "pass": close < vwap_v, "detail": f"close {close:.2f} < vwap {vwap_v:.2f}"},
        {"name": "Below EMA20", "pass": close < ema_v, "detail": f"close {close:.2f} < ema {ema_v:.2f}"},
        {"name": f"Volume > {vol_mult}x prev", "pass": vol_ratio > vol_mult, "detail": f"ratio {vol_ratio:.2f}"},
        {"name": f"ADX > {adx_min}", "pass": adx_v > adx_min, "detail": f"adx {adx_v:.2f}"},
        {"name": f"VIX > {vix_min}", "pass": vix > vix_min, "detail": f"vix {vix:.2f}"},
    ]
    bull = all(r["pass"] for r in bull_reasons)
    bear = all(r["pass"] for r in bear_reasons)
    if bull and not bear:
        return "CE", bull_reasons
    if bear and not bull:
        return "PE", bear_reasons
    # not a signal: return the more "promising" set (more passes)
    bull_pass = sum(r["pass"] for r in bull_reasons)
    bear_pass = sum(r["pass"] for r in bear_reasons)
    if bull_pass >= bear_pass:
        return None, bull_reasons
    return None, bear_reasons


def compute_current_signal(cfg: InstrumentConfig, cfg_dict: dict, vix_override: Optional[float] = None,
                           anchor_price: Optional[float] = None) -> dict:
    """Build a recent-data DataFrame (live if Kite connected, synthetic otherwise)
    and evaluate the latest candle. Always reports the data source so the UI
    can never mistake a synthetic signal for a live one.
    """
    from market_data import get_market_data
    df, data_source = get_market_data(cfg, days=3, anchor_price=anchor_price,
                                       seed=int(datetime.now().timestamp()) % 10000)
    df = add_indicators(df, ema_period=cfg_dict.get("ema_period", 20))
    if cfg_dict.get("use_opening_range", False):
        df = add_opening_range(df, minutes=int(cfg_dict.get("opening_range_minutes", 15)))
    # take last two valid rows
    valid = df.dropna(subset=["ema20", "vwap", "adx"]).iloc[-2:]
    if len(valid) < 2:
        return {
            "instrument": cfg.name,
            "signal": None,
            "reasons": [],
            "indicators": {"vwap": 0, "ema20": 0, "adx": 0, "vix": 0, "volume_ratio": 0},
            "atm_strike": 0,
            "expiry": "",
            "spot": float(df["close"].iloc[-1]) if len(df) else 0.0,
            "symbol": "",
            "source": data_source,
        }
    prev = valid.iloc[-2]
    cur = valid.iloc[-1]
    vix = vix_override if vix_override is not None else float(cur["vix"])
    signal, reasons = evaluate_row(cur, prev, cfg_dict, vix)
    spot = float(cur["close"])
    strike = atm_strike(cfg, spot)
    expiry = next_expiry_for(cfg)
    sym = option_symbol(cfg, strike, signal or "CE", expiry)
    return {
        "instrument": cfg.name,
        "signal": signal,
        "reasons": reasons,
        "indicators": {
            "vwap": round(float(cur["vwap"]), 2),
            "ema20": round(float(cur["ema20"]), 2),
            "adx": round(float(cur["adx"]), 2),
            "vix": round(float(vix), 2),
            "volume_ratio": round(float(cur["volume"]) / float(prev["volume"]) if prev["volume"] else 0, 2),
        },
        "breakout_reference": "opening_range" if any(
            r["name"] in ("Opening range breakout", "Opening range breakdown") for r in reasons
        ) else "prev_candle",
        "atm_strike": strike,
        "expiry": format_expiry(expiry),
        "spot": round(spot, 2),
        "symbol": sym,
        "source": data_source,
        "bars_evaluated": int(len(df)),
    }


def position_size(*, capital: float, risk_pct: float, entry_price: float, sl_pct: float, lot_size: int) -> int:
    """Return number of lots (floored). Falls back to 1 lot if math degenerates."""
    risk_amount = capital * (risk_pct / 100.0)
    per_lot_risk = entry_price * (sl_pct / 100.0) * lot_size
    if per_lot_risk <= 0:
        return 1
    lots = int(risk_amount // per_lot_risk)
    return max(1, lots)
