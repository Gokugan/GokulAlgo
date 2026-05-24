"""Backtesting engine for ORB Strategy Lab.

Runs the same 6-filter ORB logic on synthetic 15-min data and computes
the full metric suite required by the frontend.
"""
from __future__ import annotations
from datetime import datetime, time, timedelta
from typing import Optional
import math
import pandas as pd
import numpy as np
import pytz

from instruments import InstrumentConfig, get_instrument, atm_strike
from indicators import add_indicators
from synthetic import generate_underlying, option_premium_from_underlying
from strategy import evaluate_row, position_size

IST = pytz.timezone("Asia/Kolkata")


def _within(t: time, start: str, end: str) -> bool:
    sh, sm = [int(x) for x in start.split(":")]
    eh, em = [int(x) for x in end.split(":")]
    return time(sh, sm) <= t <= time(eh, em)


def run_backtest(params: dict) -> dict:
    instrument = params.get("instrument", "NIFTY 50")
    cfg: InstrumentConfig = get_instrument(instrument)

    period_days = int(params.get("period_days", 180))
    capital = float(params.get("capital", 100000.0))
    risk_pct = float(params.get("risk_per_trade_pct", 1.5))
    sl_pct = float(params.get("sl_pct", 12.0))
    tp_pct = float(params.get("tp_pct", 20.0))
    max_trades_per_day = int(params.get("max_trades_per_day", 2))
    entry_start = params.get("entry_start", "09:30")
    entry_end = params.get("entry_end", "11:30")
    hard_exit = params.get("hard_exit_time", "15:00")
    regime_filter = params.get("regime", "all")  # all / trending / sideways / high_vix
    seed = int(params.get("seed", 7))

    cfg_dict = {
        "ema_period": int(params.get("ema_period", 20)),
        "volume_multiplier": float(params.get("volume_multiplier", 1.5)),
        "adx_min": float(params.get("adx_min", 20)),
        "vix_min": float(params.get("vix_min", 13.0)),
    }

    df = generate_underlying(cfg, days=period_days + 5, seed=seed)
    df = add_indicators(df, ema_period=cfg_dict["ema_period"])
    df = df.dropna(subset=["ema20", "vwap", "adx", "prev_high", "prev_low", "prev_volume"]).copy()

    trades: list[dict] = []
    equity = capital
    equity_curve: list[float] = []
    daily_pnl_by_date: dict[str, float] = {}

    # group by day
    df["day"] = df.index.date
    for day, day_df in df.groupby("day"):
        # apply regime filter at the day level
        day_regime = day_df["regime"].iloc[0]
        if regime_filter not in ("all", None, "") and day_regime != regime_filter:
            equity_curve.append(equity)
            continue

        trades_today = 0
        sl_directions_blocked: set[str] = set()
        open_pos: Optional[dict] = None

        for ts, row in day_df.iterrows():
            tt: time = ts.time()
            # close any open position by SL/TP using premium model
            if open_pos:
                premium = float(option_premium_from_underlying(
                    pd.Series([row["close"]]), open_pos["strike"], open_pos["option_type"], open_pos["vix"]
                ).iloc[0])
                pnl_pct = (premium - open_pos["entry_price"]) / open_pos["entry_price"] * 100.0
                exit_reason = None
                if pnl_pct <= -sl_pct:
                    exit_reason = "SL"
                elif pnl_pct >= tp_pct:
                    exit_reason = "TP"
                elif tt >= time(*[int(x) for x in hard_exit.split(":")]):
                    exit_reason = "HardExit"

                if exit_reason:
                    qty = open_pos["lots"] * cfg.lot_size
                    pnl_inr = (premium - open_pos["entry_price"]) * qty
                    equity += pnl_inr
                    hold_min = int((ts - open_pos["entry_ts"]).total_seconds() / 60)
                    trades.append({
                        "date": str(day),
                        "type": open_pos["option_type"],
                        "entry_price": round(open_pos["entry_price"], 2),
                        "exit_price": round(premium, 2),
                        "pnl": round(pnl_inr, 2),
                        "pnl_pct": round(pnl_pct, 2),
                        "hold_minutes": hold_min,
                        "outcome": "win" if pnl_inr > 0 else "loss",
                        "exit_reason": exit_reason,
                        "regime": open_pos["regime"],
                    })
                    if exit_reason == "SL":
                        sl_directions_blocked.add(open_pos["option_type"])
                    daily_pnl_by_date[str(day)] = daily_pnl_by_date.get(str(day), 0.0) + pnl_inr
                    open_pos = None
                    continue

            # entry conditions
            if open_pos is not None:
                continue
            if trades_today >= max_trades_per_day:
                continue
            if not _within(tt, entry_start, entry_end):
                continue

            # previous row inside same day
            try:
                prev = day_df.loc[:ts].iloc[-2]
            except IndexError:
                continue
            vix = float(row["vix"])
            signal, _reasons = evaluate_row(row, prev, cfg_dict, vix)
            if signal is None:
                continue
            if signal in sl_directions_blocked:
                continue

            strike = atm_strike(cfg, float(row["close"]))
            entry_premium = float(option_premium_from_underlying(
                pd.Series([row["close"]]), strike, signal, vix
            ).iloc[0])
            lots = position_size(
                capital=capital, risk_pct=risk_pct,
                entry_price=entry_premium, sl_pct=sl_pct,
                lot_size=cfg.lot_size,
            )
            open_pos = {
                "entry_ts": ts,
                "entry_price": entry_premium,
                "option_type": signal,
                "strike": strike,
                "lots": lots,
                "vix": vix,
                "regime": day_regime,
            }
            trades_today += 1

        # end-of-day cleanup if still open
        if open_pos:
            last = day_df.iloc[-1]
            premium = float(option_premium_from_underlying(
                pd.Series([last["close"]]), open_pos["strike"], open_pos["option_type"], open_pos["vix"]
            ).iloc[0])
            qty = open_pos["lots"] * cfg.lot_size
            pnl_inr = (premium - open_pos["entry_price"]) * qty
            equity += pnl_inr
            trades.append({
                "date": str(day),
                "type": open_pos["option_type"],
                "entry_price": round(open_pos["entry_price"], 2),
                "exit_price": round(premium, 2),
                "pnl": round(pnl_inr, 2),
                "pnl_pct": round((premium - open_pos["entry_price"]) / open_pos["entry_price"] * 100, 2),
                "hold_minutes": int((last.name - open_pos["entry_ts"]).total_seconds() / 60),
                "outcome": "win" if pnl_inr > 0 else "loss",
                "exit_reason": "HardExit",
                "regime": open_pos["regime"],
            })
            daily_pnl_by_date[str(day)] = daily_pnl_by_date.get(str(day), 0.0) + pnl_inr
            open_pos = None

        equity_curve.append(round(equity, 2))

    # ---- metrics ----
    total = len(trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    win_count = len(wins)
    loss_count = len(losses)
    win_rate = (win_count / total * 100) if total else 0.0

    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (gross_win if gross_win > 0 else 0.0)

    peak = capital
    max_dd = 0.0
    for v in equity_curve:
        peak = max(peak, v)
        dd = (peak - v) / peak * 100 if peak > 0 else 0
        max_dd = max(max_dd, dd)

    net_return_pct = (equity - capital) / capital * 100.0 if capital else 0.0
    avg_hold = float(np.mean([t["hold_minutes"] for t in trades])) if trades else 0.0

    # max consecutive losses
    max_consec_loss = 0
    streak = 0
    for t in trades:
        if t["pnl"] <= 0:
            streak += 1
            max_consec_loss = max(max_consec_loss, streak)
        else:
            streak = 0

    avg_win_pct = float(np.mean([t["pnl_pct"] for t in wins])) if wins else 0.0
    avg_loss_pct = float(np.mean([abs(t["pnl_pct"]) for t in losses])) if losses else 0.0
    loss_rate = (loss_count / total) if total else 0.0
    expectancy = ((win_rate / 100) * avg_win_pct) - (loss_rate * avg_loss_pct)
    rr = (avg_win_pct / avg_loss_pct) if avg_loss_pct > 0 else 0.0

    # monthly pnl
    monthly: dict[str, float] = {}
    for t in trades:
        m = t["date"][:7]
        monthly[m] = monthly.get(m, 0.0) + t["pnl"]
    monthly_pnl = [
        {"month": k, "pnl_pct": round(v / capital * 100, 2)}
        for k, v in sorted(monthly.items())
    ]

    # regime breakdown
    regime_break = {}
    for r in ("trending", "sideways", "high_vix"):
        rtrades = [t for t in trades if t["regime"] == r]
        rw = sum(1 for t in rtrades if t["pnl"] > 0)
        regime_break[r] = {
            "win_rate": round((rw / len(rtrades) * 100) if rtrades else 0.0, 2),
            "trades": len(rtrades),
        }

    trade_log = trades[-20:] if len(trades) > 20 else trades
    trade_log = [
        {
            "date": t["date"],
            "type": t["type"],
            "entry_price": t["entry_price"],
            "exit_price": t["exit_price"],
            "pnl": round(t["pnl"], 2),
            "hold_minutes": t["hold_minutes"],
            "outcome": t["outcome"],
        }
        for t in reversed(trade_log)
    ]

    return {
        "instrument": instrument,
        "lot_size": cfg.lot_size,
        "strike_step": cfg.strike_step,
        "expiry": cfg.expiry_label,
        "total_trades": total,
        "win_count": win_count,
        "loss_count": loss_count,
        "win_rate": round(win_rate, 2),
        "profit_factor": round(profit_factor, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "net_return_pct": round(net_return_pct, 2),
        "avg_hold_minutes": round(avg_hold, 1),
        "max_consecutive_losses": max_consec_loss,
        "expectancy_per_trade": round(expectancy, 2),
        "rr_ratio": round(rr, 2),
        "equity_curve": equity_curve,
        "monthly_pnl": monthly_pnl,
        "trade_log": trade_log,
        "regime_breakdown": regime_break,
        "final_equity": round(equity, 2),
        "capital": capital,
    }
