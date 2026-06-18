"""Backtesting engine for ORB Strategy Lab — Institutional grade.

Returns:
  - all classic metrics (preserved from v1)
  - advanced risk metrics (Sharpe, Sortino, Calmar, Recovery Factor, MAE/MFE, exposure)
  - drawdown series, max/avg DD duration, drawdown waterfall
  - benchmark curve (buy-hold of synthetic underlying)
  - regime ribbon (per-day regime tag)
  - daily returns + rolling Sharpe / volatility
  - rich trade log with per-trade MAE/MFE, weekday, regime, vix bucket, expiry flag, replay candles
  - deterministic AI insights + Strategy Health Score
"""
from __future__ import annotations
from datetime import datetime, time, timedelta, date as date_cls
from typing import Optional, List, Dict, Any
import math
import pandas as pd
import numpy as np
import pytz

from instruments import InstrumentConfig, get_instrument, atm_strike
from indicators import add_indicators
from synthetic import option_premium_from_underlying
from market_data import get_market_data
from strategy import evaluate_row, position_size
from analytics import (
    sharpe_ratio, sortino_ratio, calmar_ratio, recovery_factor,
    drawdown_series, drawdown_waterfall, max_dd_duration_days, avg_dd_duration_days,
    rolling_sharpe, rolling_volatility, benchmark_curve, daily_returns_from_equity,
    cagr, skewness, kurtosis,
)
from insights import generate_insights, health_score

IST = pytz.timezone("Asia/Kolkata")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _within(t: time, start: str, end: str) -> bool:
    sh, sm = [int(x) for x in start.split(":")]
    eh, em = [int(x) for x in end.split(":")]
    return time(sh, sm) <= t <= time(eh, em)


def _session_window(session_filter: Optional[str], default_start: str, default_end: str) -> tuple[str, str]:
    if not session_filter or session_filter == "all":
        return default_start, default_end
    if session_filter == "morning":
        return ("09:30", "10:30")
    if session_filter == "power_hour":
        return ("14:00", "14:45")
    return default_start, default_end


def _exclude_lunch(t: time) -> bool:
    return time(12, 30) <= t <= time(13, 30)


def _is_expiry_week(d: date_cls, expiry_weekday: int) -> bool:
    """Mon..Fri proximity check."""
    today_dow = d.weekday()
    # within this trading week, will expiry occur on or after today?
    days_until_expiry = (expiry_weekday - today_dow) % 7
    return days_until_expiry <= 4   # current week


def _apply_event_filters(day_regime: str, day_vix: float, day_gap_pct: float,
                         day_dt: pd.Timestamp, expiry_weekday: int,
                         filters: List[str]) -> bool:
    """Return True if the day passes ALL selected event filters."""
    if not filters:
        return True
    for f in filters:
        if f == "high_vix" and day_vix <= 18:
            return False
        if f == "low_vix" and day_vix >= 13:
            return False
        if f == "trending" and day_regime != "trending":
            return False
        if f == "sideways" and day_regime != "sideways":
            return False
        if f == "bullish" and day_gap_pct < 0.2:
            return False
        if f == "bearish" and day_gap_pct > -0.2:
            return False
        if f == "expiry_week" and not _is_expiry_week(day_dt.date(), expiry_weekday):
            return False
        if f == "gap_up" and day_gap_pct < 0.3:
            return False
        if f == "gap_down" and day_gap_pct > -0.3:
            return False
        # weekday filters
        if f.startswith("dow_"):
            try:
                target = int(f.split("_")[1])
                if day_dt.weekday() != target:
                    return False
            except Exception:
                pass
    return True


# ---------------------------------------------------------------------------
# main entrypoint
# ---------------------------------------------------------------------------

def run_backtest(params: dict) -> dict:
    instrument = params.get("instrument", "NIFTY 50")
    cfg: InstrumentConfig = get_instrument(instrument)

    capital = float(params.get("capital", 100000.0))
    risk_pct = float(params.get("risk_per_trade_pct", 1.5))
    sl_pct = float(params.get("sl_pct", 12.0))
    tp_pct = float(params.get("tp_pct", 20.0))
    max_trades_per_day = int(params.get("max_trades_per_day", 2))
    default_entry_start = params.get("entry_start", "09:30")
    default_entry_end = params.get("entry_end", "11:30")
    hard_exit = params.get("hard_exit_time", "15:00")
    regime_filter = params.get("regime", "all")
    seed = int(params.get("seed", 7))

    # session filter (morning / power_hour / exclude_lunch / all)
    session_filter = params.get("session_filter")
    if session_filter == "exclude_lunch":
        entry_start, entry_end = default_entry_start, default_entry_end
        skip_lunch = True
    else:
        entry_start, entry_end = _session_window(session_filter, default_entry_start, default_entry_end)
        skip_lunch = False

    # date window
    from_date = params.get("from_date")   # YYYY-MM-DD or None
    to_date = params.get("to_date")
    period_days = int(params.get("period_days", 180))
    if from_date and to_date:
        try:
            d_from = datetime.strptime(from_date, "%Y-%m-%d").date()
            d_to = datetime.strptime(to_date, "%Y-%m-%d").date()
            period_days = max(7, (d_to - d_from).days + 1)
        except Exception:
            d_from = d_to = None
    else:
        d_from = d_to = None

    event_filters = params.get("event_filters") or []
    if isinstance(event_filters, str):
        event_filters = [event_filters]

    cfg_dict = {
        "ema_period": int(params.get("ema_period", 20)),
        "volume_multiplier": float(params.get("volume_multiplier", 1.5)),
        "adx_min": float(params.get("adx_min", 20)),
        "vix_min": float(params.get("vix_min", 13.0)),
    }

    # --- generate data ---
    # --- generate data (live Kite history when connected, anchored synthetic otherwise) ---
    anchor_price = params.get("anchor_price")  # supplied by /api/backtest endpoint
    df, data_source = get_market_data(
        cfg, days=period_days + 5, anchor_price=anchor_price, seed=seed,
    )
    df = add_indicators(df, ema_period=cfg_dict["ema_period"])
    df = df.dropna(subset=["ema20", "vwap", "adx", "prev_high", "prev_low", "prev_volume"]).copy()
    df["day"] = df.index.date

    # --- per-day metadata ---
    day_meta: dict = {}
    prev_close = None
    for d, day_df in df.groupby("day"):
        day_open = float(day_df["open"].iloc[0])
        day_close = float(day_df["close"].iloc[-1])
        day_regime = day_df["regime"].iloc[0]
        day_vix = float(day_df["vix"].iloc[0])
        gap_pct = ((day_open - prev_close) / prev_close * 100) if prev_close else 0.0
        prev_close = day_close
        day_meta[d] = {
            "regime": day_regime,
            "vix": day_vix,
            "gap_pct": gap_pct,
            "open": day_open,
            "close": day_close,
        }

    trades: list = []
    equity = capital
    equity_curve: list[float] = []
    day_index = 0
    underlying_close_by_day: list = []
    days_in_position = 0
    days_eligible = 0

    # Pre-filter days
    day_groups = list(df.groupby("day"))

    for day, day_df in day_groups:
        meta = day_meta[day]
        day_dt = pd.Timestamp(day)
        underlying_close_by_day.append(meta["close"])

        # date window
        if d_from and d_to and (day < d_from or day > d_to):
            equity_curve.append(equity)
            day_index += 1
            continue

        # legacy regime filter
        if regime_filter not in ("all", None, "") and meta["regime"] != regime_filter:
            equity_curve.append(equity)
            day_index += 1
            continue

        # event filters
        if not _apply_event_filters(meta["regime"], meta["vix"], meta["gap_pct"],
                                    day_dt, cfg.expiry_weekday, event_filters):
            equity_curve.append(equity)
            day_index += 1
            continue

        days_eligible += 1

        trades_today = 0
        sl_directions_blocked: set = set()
        open_pos: Optional[dict] = None
        in_position_this_day = False

        # per-trade replay buffer
        candles_this_day = day_df[["open", "high", "low", "close", "volume", "ema20", "vwap"]].copy()
        candles_this_day["ts"] = candles_this_day.index

        # MAE/MFE tracking
        max_favorable: Optional[float] = None
        max_adverse: Optional[float] = None

        for ts, row in day_df.iterrows():
            tt: time = ts.time()

            # ---- exit logic ----
            if open_pos:
                in_position_this_day = True
                premium = float(option_premium_from_underlying(
                    pd.Series([row["close"]]), open_pos["strike"], open_pos["option_type"], open_pos["vix"]
                ).iloc[0])
                # update MAE/MFE in premium points
                diff = premium - open_pos["entry_price"]
                if max_favorable is None or diff > max_favorable:
                    max_favorable = diff
                if max_adverse is None or diff < max_adverse:
                    max_adverse = diff

                pnl_pct = diff / open_pos["entry_price"] * 100.0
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

                    # build replay candle slice (entry to exit, padded ±4 candles)
                    entry_ts = open_pos["entry_ts"]
                    exit_ts = ts
                    pad = pd.Timedelta(minutes=60)
                    slc = candles_this_day[
                        (candles_this_day["ts"] >= entry_ts - pad) &
                        (candles_this_day["ts"] <= exit_ts + pad)
                    ]
                    replay = [
                        {
                            "ts": r["ts"].isoformat(),
                            "open": float(r["open"]), "high": float(r["high"]),
                            "low": float(r["low"]), "close": float(r["close"]),
                            "volume": int(r["volume"]),
                            "ema20": float(r["ema20"]) if not pd.isna(r["ema20"]) else None,
                            "vwap": float(r["vwap"]) if not pd.isna(r["vwap"]) else None,
                        }
                        for _, r in slc.iterrows()
                    ]

                    trade = {
                        "idx": len(trades),
                        "date": str(day),
                        "day_idx": day_index,
                        "type": open_pos["option_type"],
                        "entry_ts": entry_ts.isoformat(),
                        "exit_ts": exit_ts.isoformat(),
                        "entry_time_str": entry_ts.strftime("%H:%M"),
                        "exit_time_str": exit_ts.strftime("%H:%M"),
                        "entry_price": round(open_pos["entry_price"], 2),
                        "exit_price": round(premium, 2),
                        "underlying_at_entry": round(open_pos["underlying"], 2),
                        "underlying_at_exit": round(float(row["close"]), 2),
                        "strike": open_pos["strike"],
                        "quantity": qty,
                        "lots": open_pos["lots"],
                        "pnl": round(pnl_inr, 2),
                        "pnl_pct": round(pnl_pct, 2),
                        "hold_minutes": hold_min,
                        "outcome": "win" if pnl_inr > 0 else "loss",
                        "exit_reason": exit_reason,
                        "regime": meta["regime"],
                        "weekday": day_dt.weekday(),
                        "vix_at_entry": round(open_pos["vix"], 2),
                        "volume_ratio_at_entry": round(open_pos["volume_ratio"], 2),
                        "adx_at_entry": round(open_pos["adx"], 2),
                        "gap_pct": round(meta["gap_pct"], 3),
                        "is_expiry_week": _is_expiry_week(day, cfg.expiry_weekday),
                        "mae": round(float(max_adverse) if max_adverse is not None else 0, 2),
                        "mfe": round(float(max_favorable) if max_favorable is not None else 0, 2),
                        "mae_pct": round((max_adverse / open_pos["entry_price"] * 100) if max_adverse else 0, 2),
                        "mfe_pct": round((max_favorable / open_pos["entry_price"] * 100) if max_favorable else 0, 2),
                        "replay": replay,
                        "filter_checks": open_pos.get("filter_checks", []),
                        "sl_line": round(open_pos["entry_price"] * (1 - sl_pct / 100), 2),
                        "tp_line": round(open_pos["entry_price"] * (1 + tp_pct / 100), 2),
                    }
                    trades.append(trade)
                    if exit_reason == "SL":
                        sl_directions_blocked.add(open_pos["option_type"])
                    open_pos = None
                    max_favorable = None
                    max_adverse = None
                    continue

            # ---- entry logic ----
            if open_pos is not None:
                continue
            if trades_today >= max_trades_per_day:
                continue
            if not _within(tt, entry_start, entry_end):
                continue
            if skip_lunch and _exclude_lunch(tt):
                continue

            try:
                prev = day_df.loc[:ts].iloc[-2]
            except IndexError:
                continue
            vix = float(row["vix"])
            signal, reasons = evaluate_row(row, prev, cfg_dict, vix)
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
            vol_ratio = float(row["volume"]) / float(prev["volume"]) if prev["volume"] else 0.0
            open_pos = {
                "entry_ts": ts,
                "entry_price": entry_premium,
                "option_type": signal,
                "strike": strike,
                "lots": lots,
                "vix": vix,
                "regime": meta["regime"],
                "underlying": float(row["close"]),
                "volume_ratio": vol_ratio,
                "adx": float(row["adx"]),
                "filter_checks": [
                    {"name": r["name"], "pass": r["pass"]} for r in reasons
                ],
            }
            trades_today += 1
            max_favorable = 0.0
            max_adverse = 0.0

        # end-of-day flush
        if open_pos:
            in_position_this_day = True
            last = day_df.iloc[-1]
            premium = float(option_premium_from_underlying(
                pd.Series([last["close"]]), open_pos["strike"], open_pos["option_type"], open_pos["vix"]
            ).iloc[0])
            qty = open_pos["lots"] * cfg.lot_size
            pnl_inr = (premium - open_pos["entry_price"]) * qty
            equity += pnl_inr
            entry_ts = open_pos["entry_ts"]
            exit_ts = last.name
            pad = pd.Timedelta(minutes=60)
            slc = candles_this_day[
                (candles_this_day["ts"] >= entry_ts - pad) &
                (candles_this_day["ts"] <= exit_ts + pad)
            ]
            replay = [
                {
                    "ts": r["ts"].isoformat(),
                    "open": float(r["open"]), "high": float(r["high"]),
                    "low": float(r["low"]), "close": float(r["close"]),
                    "volume": int(r["volume"]),
                    "ema20": float(r["ema20"]) if not pd.isna(r["ema20"]) else None,
                    "vwap": float(r["vwap"]) if not pd.isna(r["vwap"]) else None,
                }
                for _, r in slc.iterrows()
            ]
            trades.append({
                "idx": len(trades),
                "date": str(day),
                "day_idx": day_index,
                "type": open_pos["option_type"],
                "entry_ts": entry_ts.isoformat(),
                "exit_ts": exit_ts.isoformat(),
                "entry_time_str": entry_ts.strftime("%H:%M"),
                "exit_time_str": exit_ts.strftime("%H:%M"),
                "entry_price": round(open_pos["entry_price"], 2),
                "exit_price": round(premium, 2),
                "underlying_at_entry": round(open_pos["underlying"], 2),
                "underlying_at_exit": round(float(last["close"]), 2),
                "strike": open_pos["strike"],
                "quantity": qty,
                "lots": open_pos["lots"],
                "pnl": round(pnl_inr, 2),
                "pnl_pct": round((premium - open_pos["entry_price"]) / open_pos["entry_price"] * 100, 2),
                "hold_minutes": int((exit_ts - entry_ts).total_seconds() / 60),
                "outcome": "win" if pnl_inr > 0 else "loss",
                "exit_reason": "HardExit",
                "regime": meta["regime"],
                "weekday": day_dt.weekday(),
                "vix_at_entry": round(open_pos["vix"], 2),
                "volume_ratio_at_entry": round(open_pos["volume_ratio"], 2),
                "adx_at_entry": round(open_pos["adx"], 2),
                "gap_pct": round(meta["gap_pct"], 3),
                "is_expiry_week": _is_expiry_week(day, cfg.expiry_weekday),
                "mae": round(float(max_adverse) if max_adverse is not None else 0, 2),
                "mfe": round(float(max_favorable) if max_favorable is not None else 0, 2),
                "mae_pct": round((max_adverse / open_pos["entry_price"] * 100) if max_adverse else 0, 2),
                "mfe_pct": round((max_favorable / open_pos["entry_price"] * 100) if max_favorable else 0, 2),
                "replay": replay,
                "filter_checks": open_pos.get("filter_checks", []),
                "sl_line": round(open_pos["entry_price"] * (1 - sl_pct / 100), 2),
                "tp_line": round(open_pos["entry_price"] * (1 + tp_pct / 100), 2),
            })
            open_pos = None
            max_favorable = None
            max_adverse = None

        if in_position_this_day:
            days_in_position += 1
        equity_curve.append(round(equity, 2))
        day_index += 1

    # =================================================================
    # METRICS
    # =================================================================
    total = len(trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    win_count = len(wins)
    loss_count = len(losses)
    win_rate = (win_count / total * 100) if total else 0.0
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (gross_win if gross_win > 0 else 0.0)
    max_dd_pct = max([abs(d) for d in drawdown_series(equity_curve)] or [0.0])
    max_dd_pct = float(max_dd_pct)

    net_return_pct = (equity - capital) / capital * 100.0 if capital else 0.0
    avg_hold = float(np.mean([t["hold_minutes"] for t in trades])) if trades else 0.0
    max_consec_loss = 0
    streak = 0
    max_consec_win = 0
    win_streak = 0
    for t in trades:
        if t["pnl"] <= 0:
            streak += 1
            max_consec_loss = max(max_consec_loss, streak)
            win_streak = 0
        else:
            win_streak += 1
            max_consec_win = max(max_consec_win, win_streak)
            streak = 0

    avg_win_pct = float(np.mean([t["pnl_pct"] for t in wins])) if wins else 0.0
    avg_loss_pct = float(np.mean([abs(t["pnl_pct"]) for t in losses])) if losses else 0.0
    loss_rate = (loss_count / total) if total else 0.0
    expectancy = ((win_rate / 100) * avg_win_pct) - (loss_rate * avg_loss_pct)
    rr = (avg_win_pct / avg_loss_pct) if avg_loss_pct > 0 else 0.0

    # advanced
    daily_rets = daily_returns_from_equity(equity_curve)
    sharpe = sharpe_ratio(daily_rets)
    sortino = sortino_ratio(daily_rets)
    calmar = calmar_ratio(net_return_pct, max_dd_pct)
    rec_factor = recovery_factor(equity - capital, max_dd_pct * capital / 100)
    max_dd_dur = max_dd_duration_days(equity_curve)
    avg_dd_dur = avg_dd_duration_days(equity_curve)
    waterfall = drawdown_waterfall(equity_curve, top_n=6)
    dd_series = drawdown_series(equity_curve)
    roll_sharpe = rolling_sharpe(daily_rets, window=30)
    roll_vol = rolling_volatility(daily_rets, window=20)
    cagr_pct = cagr(capital, equity, len(equity_curve))
    bench = benchmark_curve(underlying_close_by_day, capital)
    exposure = (days_in_position / max(1, len(equity_curve))) * 100.0
    avg_mae = float(np.mean([t["mae_pct"] for t in trades])) if trades else 0.0
    avg_mfe = float(np.mean([t["mfe_pct"] for t in trades])) if trades else 0.0
    skew = skewness([t["pnl_pct"] for t in trades])
    kurt = kurtosis([t["pnl_pct"] for t in trades])

    # monthly P&L
    monthly: dict = {}
    for t in trades:
        m = t["date"][:7]
        monthly[m] = monthly.get(m, 0.0) + t["pnl"]
    monthly_pnl = [
        {"month": k, "pnl": round(v, 2), "pnl_pct": round(v / capital * 100, 2)}
        for k, v in sorted(monthly.items())
    ]

    # monthly heatmap (year × month)
    heat: dict = {}
    for t in trades:
        y, m = int(t["date"][:4]), int(t["date"][5:7])
        heat.setdefault(y, {})
        heat[y][m] = heat[y].get(m, 0.0) + t["pnl"]
    heatmap = []
    for y in sorted(heat.keys()):
        row = {"year": y, "months": []}
        for m in range(1, 13):
            v = heat[y].get(m)
            row["months"].append({"month": m, "pnl": round(v, 2) if v is not None else None})
        heatmap.append(row)

    # weekday × hour heatmap
    wh = {}
    for t in trades:
        w = t["weekday"]
        h = int(t["entry_time_str"].split(":")[0])
        wh.setdefault((w, h), []).append(t["pnl"])
    wh_heatmap = []
    for w in range(5):
        for h in range(9, 16):
            arr = wh.get((w, h), [])
            wh_heatmap.append({
                "weekday": w, "hour": h,
                "trades": len(arr),
                "avg_pnl": round(float(np.mean(arr)) if arr else 0, 2),
                "total_pnl": round(float(np.sum(arr)) if arr else 0, 2),
            })

    # regime breakdown
    regime_break: dict = {}
    for r in ("trending", "sideways", "high_vix"):
        rtrades = [t for t in trades if t["regime"] == r]
        rw = sum(1 for t in rtrades if t["pnl"] > 0)
        pnl = sum(t["pnl"] for t in rtrades)
        regime_break[r] = {
            "win_rate": round((rw / len(rtrades) * 100) if rtrades else 0.0, 2),
            "trades": len(rtrades),
            "pnl": round(pnl, 2),
            "contribution_pct": round((pnl / (equity - capital) * 100) if (equity - capital) != 0 else 0, 2),
        }

    # regime ribbon: one entry per day
    regime_ribbon = []
    for i, (d, _) in enumerate(day_groups):
        regime_ribbon.append({"idx": i, "regime": day_meta[d]["regime"], "vix": round(day_meta[d]["vix"], 2)})

    # last 50 trades for the journal table (full payload)
    trade_log_full = trades[-50:]
    # last 20 for the compact display
    trade_log = list(reversed(trade_log_full[-20:]))

    # insights + health score
    insights = generate_insights(trades, waterfall)
    health = health_score(
        sharpe=sharpe,
        max_dd_pct=max_dd_pct,
        rolling_sharpe_series=roll_sharpe,
        total_trades=total,
        regime_breakdown=regime_break,
    )

    return {
        # ---- classic metrics (preserved) ----
        "instrument": instrument,
        "lot_size": cfg.lot_size,
        "strike_step": cfg.strike_step,
        "expiry": cfg.expiry_label,
        "capital": capital,
        "final_equity": round(equity, 2),
        "total_trades": total,
        "win_count": win_count,
        "loss_count": loss_count,
        "win_rate": round(win_rate, 2),
        "profit_factor": round(profit_factor, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "net_return_pct": round(net_return_pct, 2),
        "avg_hold_minutes": round(avg_hold, 1),
        "max_consecutive_losses": max_consec_loss,
        "max_consecutive_wins": max_consec_win,
        "expectancy_per_trade": round(expectancy, 2),
        "rr_ratio": round(rr, 2),
        "equity_curve": equity_curve,
        "monthly_pnl": monthly_pnl,
        "trade_log": trade_log,
        "trade_log_full": trade_log_full,
        "regime_breakdown": regime_break,
        # ---- new institutional metrics ----
        "sharpe_ratio": round(sharpe, 3),
        "sortino_ratio": round(sortino, 3),
        "calmar_ratio": round(calmar, 3),
        "recovery_factor": round(rec_factor, 3),
        "cagr_pct": round(cagr_pct, 2),
        "max_dd_duration_days": max_dd_dur,
        "avg_dd_duration_days": round(avg_dd_dur, 1),
        "exposure_pct": round(exposure, 2),
        "avg_mae_pct": round(avg_mae, 2),
        "avg_mfe_pct": round(avg_mfe, 2),
        "skew": round(skew, 3),
        "kurtosis": round(kurt, 3),
        "days_total": len(equity_curve),
        "days_eligible": days_eligible,
        # ---- chart-ready series ----
        "drawdown_series": dd_series,
        "drawdown_waterfall": waterfall,
        "rolling_sharpe": roll_sharpe,
        "rolling_volatility": roll_vol,
        "benchmark_curve": bench,
        "regime_ribbon": regime_ribbon,
        "daily_returns": daily_rets,
        "monthly_heatmap": heatmap,
        "weekday_hour_heatmap": wh_heatmap,
        # ---- intelligence ----
        "insights": insights,
        "health_score": health,
        # ---- echo applied params (for UI) ----
        "applied": {
            "from_date": from_date,
            "to_date": to_date,
            "event_filters": event_filters,
            "session_filter": session_filter,
            "regime": regime_filter,
        },
        # ---- data provenance (Phase 9 — backtest now consumes get_market_data) ----
        "data_source": data_source,
        "anchor_meta": params.get("anchor_meta"),
    }
