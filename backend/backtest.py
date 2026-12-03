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

Internally split into single-responsibility phases so the orchestrator (`run_backtest`)
stays under ~90 lines while preserving the v2 payload contract byte-for-byte.
"""
from __future__ import annotations
from datetime import datetime, time, date as date_cls
from typing import Optional, List, Tuple
import pandas as pd
import numpy as np
import pytz

from instruments import InstrumentConfig, get_instrument, atm_strike, next_expiry_for
from indicators import add_indicators, add_opening_range
from market_data import get_market_data
from strategy import evaluate_row, position_size
from costs import (
    apply_slippage, round_trip_charges, describe_assumptions,
    DEFAULT_SLIPPAGE_PCT, DEFAULT_BROKERAGE_PER_ORDER,
)
from option_prices import ModelledOptionSeries, get_option_data
from analytics import (
    sharpe_ratio, sortino_ratio, calmar_ratio, recovery_factor,
    drawdown_series, drawdown_waterfall, max_dd_duration_days, avg_dd_duration_days,
    rolling_sharpe, rolling_volatility, benchmark_curve, daily_returns_from_equity,
    cagr, skewness, kurtosis,
)
from insights import generate_insights, health_score

IST = pytz.timezone("Asia/Kolkata")


# ---------------------------------------------------------------------------
# tiny helpers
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
        if f.startswith("dow_"):
            try:
                target = int(f.split("_")[1])
                if day_dt.weekday() != target:
                    return False
            except Exception:
                pass
    return True


# ---------------------------------------------------------------------------
# parameter parsing
# ---------------------------------------------------------------------------

def _parse_params(params: dict) -> dict:
    """Normalise raw payload into a flat dict the engine can consume."""
    instrument = params.get("instrument", "NIFTY 50")
    cfg: InstrumentConfig = get_instrument(instrument)

    session_filter = params.get("session_filter")
    default_entry_start = params.get("entry_start", "09:30")
    default_entry_end = params.get("entry_end", "11:30")
    if session_filter == "exclude_lunch":
        entry_start, entry_end = default_entry_start, default_entry_end
        skip_lunch = True
    else:
        entry_start, entry_end = _session_window(session_filter, default_entry_start, default_entry_end)
        skip_lunch = False

    from_date = params.get("from_date")
    to_date = params.get("to_date")
    period_days = int(params.get("period_days", 180))
    d_from = d_to = None
    if from_date and to_date:
        try:
            d_from = datetime.strptime(from_date, "%Y-%m-%d").date()
            d_to = datetime.strptime(to_date, "%Y-%m-%d").date()
            period_days = max(7, (d_to - d_from).days + 1)
        except Exception:
            d_from = d_to = None

    event_filters = params.get("event_filters") or []
    if isinstance(event_filters, str):
        event_filters = [event_filters]

    return {
        "instrument": instrument,
        "cfg": cfg,
        "capital": float(params.get("capital", 100000.0)),
        "risk_pct": float(params.get("risk_per_trade_pct", 1.5)),
        "sl_pct": float(params.get("sl_pct", 12.0)),
        "tp_pct": float(params.get("tp_pct", 20.0)),
        "max_trades_per_day": int(params.get("max_trades_per_day", 2)),
        "entry_start": entry_start,
        "entry_end": entry_end,
        "hard_exit": params.get("hard_exit_time", "15:00"),
        "regime_filter": params.get("regime", "all"),
        "seed": int(params.get("seed", 7)),
        "skip_lunch": skip_lunch,
        "session_filter": session_filter,
        "from_date": from_date,
        "to_date": to_date,
        "d_from": d_from,
        "d_to": d_to,
        "period_days": period_days,
        "event_filters": event_filters,
        "anchor_price": params.get("anchor_price"),
        "anchor_meta": params.get("anchor_meta"),
        # ---- honesty layer: real costs + real opening range + premium provenance ----
        "include_costs": bool(params.get("include_costs", True)),
        "slippage_pct": float(params.get("slippage_pct", DEFAULT_SLIPPAGE_PCT)),
        "brokerage_per_order": float(params.get("brokerage_per_order", DEFAULT_BROKERAGE_PER_ORDER)),
        "use_opening_range": bool(params.get("use_opening_range", True)),
        "opening_range_minutes": int(params.get("opening_range_minutes", 15)),
        # auto: real Kite option candles when reachable, labelled MODELLED otherwise
        "option_price_source": params.get("option_price_source", "auto"),
        "cfg_dict": {
            "ema_period": int(params.get("ema_period", 20)),
            "volume_multiplier": float(params.get("volume_multiplier", 1.5)),
            "adx_min": float(params.get("adx_min", 20)),
            "vix_min": float(params.get("vix_min", 13.0)),
            "use_opening_range": bool(params.get("use_opening_range", True)),
            "opening_range_minutes": int(params.get("opening_range_minutes", 15)),
        },
    }


# ---------------------------------------------------------------------------
# data preparation
# ---------------------------------------------------------------------------

def _load_market_frame(cfg: InstrumentConfig, period_days: int, anchor_price, seed: int,
                       ema_period: int, use_opening_range: bool = False,
                       opening_range_minutes: int = 15) -> Tuple[pd.DataFrame, str]:
    df, data_source = get_market_data(cfg, days=period_days + 5, anchor_price=anchor_price, seed=seed)
    df = add_indicators(df, ema_period=ema_period)
    if use_opening_range:
        df = add_opening_range(df, minutes=opening_range_minutes)
    df = df.dropna(subset=["ema20", "vwap", "adx", "prev_high", "prev_low", "prev_volume"]).copy()
    df["day"] = df.index.date
    return df, data_source


def _build_day_meta(df: pd.DataFrame) -> dict:
    meta: dict = {}
    prev_close = None
    for d, day_df in df.groupby("day"):
        day_open = float(day_df["open"].iloc[0])
        day_close = float(day_df["close"].iloc[-1])
        gap_pct = ((day_open - prev_close) / prev_close * 100) if prev_close else 0.0
        prev_close = day_close
        meta[d] = {
            "regime": day_df["regime"].iloc[0],
            "vix": float(day_df["vix"].iloc[0]),
            "gap_pct": gap_pct,
            "open": day_open,
            "close": day_close,
        }
    return meta


# ---------------------------------------------------------------------------
# trade record builder (deduplicates ~80 lines that used to appear twice)
# ---------------------------------------------------------------------------

def _build_replay(candles: pd.DataFrame, entry_ts: pd.Timestamp, exit_ts: pd.Timestamp) -> list:
    pad = pd.Timedelta(minutes=60)
    slc = candles[(candles["ts"] >= entry_ts - pad) & (candles["ts"] <= exit_ts + pad)]
    return [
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


def _build_trade(*, idx: int, day, day_idx: int, day_dt: pd.Timestamp, meta: dict,
                 open_pos: dict, exit_ts: pd.Timestamp, exit_price: float, exit_reason: str,
                 underlying_at_exit: float, max_adverse: Optional[float], max_favorable: Optional[float],
                 cfg: InstrumentConfig, sl_pct: float, tp_pct: float, candles: pd.DataFrame,
                 costs_ctx: dict) -> dict:
    entry_ts = open_pos["entry_ts"]
    qty = open_pos["lots"] * cfg.lot_size
    # entry_price / exit_price are post-slippage fills
    gross_pnl = (exit_price - open_pos["entry_price"]) * qty
    pnl_pct = (exit_price - open_pos["entry_price"]) / open_pos["entry_price"] * 100.0
    charges = None
    net_pnl = gross_pnl
    if costs_ctx.get("include_costs", True):
        charges = round_trip_charges(
            buy_price=open_pos["entry_price"], sell_price=exit_price, qty=qty,
            exchange=cfg.options_exchange,
            brokerage_per_order=costs_ctx.get("brokerage_per_order", DEFAULT_BROKERAGE_PER_ORDER),
        )
        net_pnl = gross_pnl - charges["total"]
    replay = _build_replay(candles, entry_ts, exit_ts)
    return {
        "idx": idx,
        "date": str(day),
        "day_idx": day_idx,
        "type": open_pos["option_type"],
        "entry_ts": entry_ts.isoformat(),
        "exit_ts": exit_ts.isoformat(),
        "entry_time_str": entry_ts.strftime("%H:%M"),
        "exit_time_str": exit_ts.strftime("%H:%M"),
        "entry_price": round(open_pos["entry_price"], 2),
        "exit_price": round(exit_price, 2),
        "underlying_at_entry": round(open_pos["underlying"], 2),
        "underlying_at_exit": round(underlying_at_exit, 2),
        "strike": open_pos["strike"],
        "quantity": qty,
        "lots": open_pos["lots"],
        "pnl": round(net_pnl, 2),
        "gross_pnl": round(gross_pnl, 2),
        "charges": charges,
        "pnl_pct": round(pnl_pct, 2),
        "option_price_source": open_pos.get("price_source", "MODELLED"),
        "hold_minutes": int((exit_ts - entry_ts).total_seconds() / 60),
        "outcome": "win" if net_pnl > 0 else "loss",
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


# ---------------------------------------------------------------------------
# per-day simulation
# ---------------------------------------------------------------------------

def _day_expiry(cfg: InstrumentConfig, day) -> object:
    """The weekly expiry a trader would have bought on `day` (a date)."""
    anchor = IST.localize(datetime.combine(day, time(9, 15)))
    return next_expiry_for(cfg, now=anchor)


def _resolve_series(p: dict, option_data, cfg: InstrumentConfig, *, day, strike: int,
                    signal: str, vix: float, ts, spot: float):
    """Pick the premium series for one trade.
    Returns (series, source). Real Kite candles when configured and reachable;
    otherwise the modelled formula - always labelled."""
    if option_data is not None and p["option_price_source"] != "modelled":
        try:
            series = option_data.day_series(cfg, strike, signal, _day_expiry(cfg, day), day)
        except Exception:
            series = None
        if series is not None:
            probe = series.price_at(ts, spot=spot, vix=vix)
            if probe is not None and probe > 0:
                return series, "KITE_HISTORICAL"
    return ModelledOptionSeries(strike, signal, vix), "MODELLED"


def _series_price(series, fallback: ModelledOptionSeries, *, ts, spot: float, vix: float):
    """Price from the chosen series; None -> modelled fallback (flags MIXED)."""
    price = series.price_at(ts, spot=spot, vix=vix)
    degraded = False
    if price is None or price <= 0:
        price = fallback.price_at(ts, spot=spot, vix=vix)
        degraded = True
    return float(price), degraded


def _simulate_day(*, day, day_df: pd.DataFrame, day_idx: int, meta: dict, p: dict,
                  trades: list, equity: float, option_data=None) -> Tuple[float, bool]:
    """Mutates `trades` in place, returns (new_equity, in_position_today)."""
    cfg = p["cfg"]
    costs_ctx = {
        "include_costs": p["include_costs"],
        "brokerage_per_order": p["brokerage_per_order"],
    }
    day_dt = pd.Timestamp(day)
    trades_today = 0
    sl_directions_blocked: set = set()
    open_pos: Optional[dict] = None
    in_position_this_day = False

    candles = day_df[["open", "high", "low", "close", "volume", "ema20", "vwap"]].copy()
    candles["ts"] = candles.index

    max_favorable: Optional[float] = None
    max_adverse: Optional[float] = None
    hard_exit_t = time(*[int(x) for x in p["hard_exit"].split(":")])

    for ts, row in day_df.iterrows():
        tt: time = ts.time()

        # ---- exit logic ----
        if open_pos:
            in_position_this_day = True
            raw_exit, degraded = _series_price(
                open_pos["series"], open_pos["fallback_series"],
                ts=ts, spot=float(row["close"]), vix=float(row["vix"]),
            )
            if degraded:
                open_pos["price_source"] = "MIXED"
            premium = apply_slippage(raw_exit, "SELL", p["slippage_pct"])
            diff = premium - open_pos["entry_price"]
            if max_favorable is None or diff > max_favorable:
                max_favorable = diff
            if max_adverse is None or diff < max_adverse:
                max_adverse = diff

            pnl_pct = diff / open_pos["entry_price"] * 100.0
            exit_reason = None
            if pnl_pct <= -p["sl_pct"]:
                exit_reason = "SL"
            elif pnl_pct >= p["tp_pct"]:
                exit_reason = "TP"
            elif tt >= hard_exit_t:
                exit_reason = "HardExit"

            if exit_reason:
                trade = _build_trade(
                    idx=len(trades), day=day, day_idx=day_idx, day_dt=day_dt, meta=meta,
                    open_pos=open_pos, exit_ts=ts, exit_price=premium, exit_reason=exit_reason,
                    underlying_at_exit=float(row["close"]),
                    max_adverse=max_adverse, max_favorable=max_favorable,
                    cfg=cfg, sl_pct=p["sl_pct"], tp_pct=p["tp_pct"], candles=candles,
                    costs_ctx=costs_ctx,
                )
                trades.append(trade)
                equity += trade["pnl"]
                if exit_reason == "SL":
                    sl_directions_blocked.add(open_pos["option_type"])
                open_pos = None
                max_favorable = None
                max_adverse = None
                continue

        # ---- entry logic ----
        if open_pos is not None:
            continue
        if trades_today >= p["max_trades_per_day"]:
            continue
        if not _within(tt, p["entry_start"], p["entry_end"]):
            continue
        if p["skip_lunch"] and _exclude_lunch(tt):
            continue

        try:
            prev = day_df.loc[:ts].iloc[-2]
        except IndexError:
            continue
        vix = float(row["vix"])
        signal, reasons = evaluate_row(row, prev, p["cfg_dict"], vix)
        if signal is None:
            continue
        if signal in sl_directions_blocked:
            continue

        spot = float(row["close"])
        strike = atm_strike(cfg, spot)
        series, price_source = _resolve_series(
            p, option_data, cfg, day=day, strike=strike, signal=signal,
            vix=vix, ts=ts, spot=spot,
        )
        fallback_series = ModelledOptionSeries(strike, signal, vix)
        raw_entry = series.price_at(ts, spot=spot, vix=vix)
        if raw_entry is None or raw_entry <= 0:
            raw_entry = fallback_series.price_at(ts, spot=spot, vix=vix)
            price_source = "MIXED" if price_source == "KITE_HISTORICAL" else "MODELLED"
        entry_premium = apply_slippage(float(raw_entry), "BUY", p["slippage_pct"])
        lots = position_size(
            capital=p["capital"], risk_pct=p["risk_pct"],
            entry_price=entry_premium, sl_pct=p["sl_pct"],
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
            "underlying": spot,
            "volume_ratio": vol_ratio,
            "adx": float(row["adx"]),
            "filter_checks": [{"name": r["name"], "pass": r["pass"]} for r in reasons],
            "series": series,
            "fallback_series": fallback_series,
            "price_source": price_source,
        }
        trades_today += 1
        max_favorable = 0.0
        max_adverse = 0.0

    # end-of-day flush
    if open_pos:
        in_position_this_day = True
        last = day_df.iloc[-1]
        raw_exit, degraded = _series_price(
            open_pos["series"], open_pos["fallback_series"],
            ts=last.name, spot=float(last["close"]), vix=float(last["vix"]),
        )
        if degraded:
            open_pos["price_source"] = "MIXED"
        premium = apply_slippage(raw_exit, "SELL", p["slippage_pct"])
        trade = _build_trade(
            idx=len(trades), day=day, day_idx=day_idx, day_dt=day_dt, meta=meta,
            open_pos=open_pos, exit_ts=last.name, exit_price=premium, exit_reason="HardExit",
            underlying_at_exit=float(last["close"]),
            max_adverse=max_adverse, max_favorable=max_favorable,
            cfg=cfg, sl_pct=p["sl_pct"], tp_pct=p["tp_pct"], candles=candles,
            costs_ctx=costs_ctx,
        )
        trades.append(trade)
        equity += trade["pnl"]

    return equity, in_position_this_day


# ---------------------------------------------------------------------------
# aggregate metrics
# ---------------------------------------------------------------------------

def _compute_core_metrics(trades: list, capital: float, equity: float, equity_curve: list) -> dict:
    total = len(trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    win_count, loss_count = len(wins), len(losses)
    win_rate = (win_count / total * 100) if total else 0.0
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (gross_win if gross_win > 0 else 0.0)
    max_dd_pct = float(max([abs(d) for d in drawdown_series(equity_curve)] or [0.0]))
    net_return_pct = (equity - capital) / capital * 100.0 if capital else 0.0
    avg_hold = float(np.mean([t["hold_minutes"] for t in trades])) if trades else 0.0

    max_consec_loss = max_consec_win = streak = win_streak = 0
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

    return {
        "total": total, "win_count": win_count, "loss_count": loss_count,
        "win_rate": win_rate, "profit_factor": profit_factor,
        "max_dd_pct": max_dd_pct, "net_return_pct": net_return_pct,
        "avg_hold": avg_hold,
        "max_consec_loss": max_consec_loss, "max_consec_win": max_consec_win,
        "expectancy": expectancy, "rr": rr,
    }


def _compute_heatmaps(trades: list, capital: float) -> dict:
    monthly: dict = {}
    for t in trades:
        m = t["date"][:7]
        monthly[m] = monthly.get(m, 0.0) + t["pnl"]
    monthly_pnl = [
        {"month": k, "pnl": round(v, 2), "pnl_pct": round(v / capital * 100, 2)}
        for k, v in sorted(monthly.items())
    ]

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

    wh: dict = {}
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

    return {"monthly_pnl": monthly_pnl, "heatmap": heatmap, "wh_heatmap": wh_heatmap}


def _compute_regime_breakdown(trades: list, equity: float, capital: float) -> dict:
    out: dict = {}
    for r in ("trending", "sideways", "high_vix"):
        rtrades = [t for t in trades if t["regime"] == r]
        rw = sum(1 for t in rtrades if t["pnl"] > 0)
        pnl = sum(t["pnl"] for t in rtrades)
        out[r] = {
            "win_rate": round((rw / len(rtrades) * 100) if rtrades else 0.0, 2),
            "trades": len(rtrades),
            "pnl": round(pnl, 2),
            "contribution_pct": round((pnl / (equity - capital) * 100) if (equity - capital) != 0 else 0, 2),
        }
    return out


# ---------------------------------------------------------------------------
# main entrypoint
# ---------------------------------------------------------------------------

def run_backtest(params: dict) -> dict:
    p = _parse_params(params)
    cfg = p["cfg"]

    # ---- data ----
    df, data_source = _load_market_frame(
        cfg, p["period_days"], p["anchor_price"], p["seed"], p["cfg_dict"]["ema_period"],
        use_opening_range=p["use_opening_range"],
        opening_range_minutes=p["opening_range_minutes"],
    )
    day_meta = _build_day_meta(df)
    day_groups = list(df.groupby("day"))

    # Real option quotes are only possible when the underlying data is LIVE and
    # the broker is reachable. Even then, expired-contract tokens are usually
    # absent from today's instrument dump, so per-day fallbacks to MODELLED
    # are expected and reported, never hidden.
    warnings: list = []
    option_data = None
    if p["option_price_source"] != "modelled" and data_source == "LIVE":
        option_data = get_option_data(cfg)
    if p["option_price_source"] == "kite" and option_data is None:
        warnings.append(
            "option_price_source='kite' requested but real option data is unavailable "
            "(broker not connected or underlying data not LIVE); modelled premiums used "
            "and labelled per trade."
        )

    # ---- simulate ----
    trades: list = []
    equity = p["capital"]
    equity_curve: list[float] = []
    underlying_close_by_day: list = []
    days_in_position = 0
    days_eligible = 0

    for day_idx, (day, day_df) in enumerate(day_groups):
        meta = day_meta[day]
        day_dt = pd.Timestamp(day)
        underlying_close_by_day.append(meta["close"])

        # filter gates: date window → legacy regime → event filters
        if p["d_from"] and p["d_to"] and (day < p["d_from"] or day > p["d_to"]):
            equity_curve.append(equity)
            continue
        if p["regime_filter"] not in ("all", None, "") and meta["regime"] != p["regime_filter"]:
            equity_curve.append(equity)
            continue
        if not _apply_event_filters(meta["regime"], meta["vix"], meta["gap_pct"],
                                    day_dt, cfg.expiry_weekday, p["event_filters"]):
            equity_curve.append(equity)
            continue

        days_eligible += 1
        equity, in_pos = _simulate_day(
            day=day, day_df=day_df, day_idx=day_idx, meta=meta, p=p,
            trades=trades, equity=equity, option_data=option_data,
        )
        if in_pos:
            days_in_position += 1
        equity_curve.append(round(equity, 2))

    # ---- aggregate metrics ----
    core = _compute_core_metrics(trades, p["capital"], equity, equity_curve)
    daily_rets = daily_returns_from_equity(equity_curve)
    sharpe = sharpe_ratio(daily_rets)
    sortino = sortino_ratio(daily_rets)
    calmar = calmar_ratio(core["net_return_pct"], core["max_dd_pct"])
    rec_factor = recovery_factor(equity - p["capital"], core["max_dd_pct"] * p["capital"] / 100)
    max_dd_dur = max_dd_duration_days(equity_curve)
    avg_dd_dur = avg_dd_duration_days(equity_curve)
    waterfall = drawdown_waterfall(equity_curve, top_n=6)
    dd_series = drawdown_series(equity_curve)
    roll_sharpe = rolling_sharpe(daily_rets, window=30)
    roll_vol = rolling_volatility(daily_rets, window=20)
    cagr_pct = cagr(p["capital"], equity, len(equity_curve))
    bench = benchmark_curve(underlying_close_by_day, p["capital"])
    exposure = (days_in_position / max(1, len(equity_curve))) * 100.0
    avg_mae = float(np.mean([t["mae_pct"] for t in trades])) if trades else 0.0
    avg_mfe = float(np.mean([t["mfe_pct"] for t in trades])) if trades else 0.0
    skew = skewness([t["pnl_pct"] for t in trades])
    kurt = kurtosis([t["pnl_pct"] for t in trades])

    heatmaps = _compute_heatmaps(trades, p["capital"])
    regime_break = _compute_regime_breakdown(trades, equity, p["capital"])

    # ---- honesty layer: cost + premium-source accounting ----
    total_charges = sum((t["charges"] or {}).get("total", 0.0) for t in trades)
    gross_pnl_total = sum(t["gross_pnl"] for t in trades)
    src_counts: dict = {}
    for t in trades:
        src_counts[t["option_price_source"]] = src_counts.get(t["option_price_source"], 0) + 1
    if src_counts.get("MODELLED") or src_counts.get("MIXED"):
        warnings.append(
            f"{src_counts.get('MODELLED', 0) + src_counts.get('MIXED', 0)} of {len(trades)} trades "
            "used modelled option premiums (crude intrinsic+extrinsic formula: no real time decay, "
            "spread or quote depth). Treat their P&L as approximate."
        )
    if data_source == "SYNTHETIC":
        warnings.append(
            "Underlying candles are SYNTHETIC (Kite not connected): the generator's regime mix is "
            "friendly to breakout strategies, so absolute win rates here are optimistic by construction. "
            "Use this to compare parameter sets, not to estimate real returns."
        )

    regime_ribbon = [
        {"idx": i, "regime": day_meta[d]["regime"], "vix": round(day_meta[d]["vix"], 2)}
        for i, (d, _) in enumerate(day_groups)
    ]
    trade_log_full = trades[-50:]
    trade_log = list(reversed(trade_log_full[-20:]))

    insights = generate_insights(trades, waterfall)
    health = health_score(
        sharpe=sharpe,
        max_dd_pct=core["max_dd_pct"],
        rolling_sharpe_series=roll_sharpe,
        total_trades=core["total"],
        regime_breakdown=regime_break,
    )

    return {
        # ---- classic metrics (preserved) ----
        "instrument": p["instrument"],
        "lot_size": cfg.lot_size,
        "strike_step": cfg.strike_step,
        "expiry": cfg.expiry_label,
        "capital": p["capital"],
        "final_equity": round(equity, 2),
        "total_trades": core["total"],
        "win_count": core["win_count"],
        "loss_count": core["loss_count"],
        "win_rate": round(core["win_rate"], 2),
        "profit_factor": round(core["profit_factor"], 2),
        "max_drawdown_pct": round(core["max_dd_pct"], 2),
        "net_return_pct": round(core["net_return_pct"], 2),
        "avg_hold_minutes": round(core["avg_hold"], 1),
        "max_consecutive_losses": core["max_consec_loss"],
        "max_consecutive_wins": core["max_consec_win"],
        "expectancy_per_trade": round(core["expectancy"], 2),
        "rr_ratio": round(core["rr"], 2),
        "equity_curve": equity_curve,
        "monthly_pnl": heatmaps["monthly_pnl"],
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
        "monthly_heatmap": heatmaps["heatmap"],
        "weekday_hour_heatmap": heatmaps["wh_heatmap"],
        # ---- intelligence ----
        "insights": insights,
        "health_score": health,
        # ---- echo applied params (for UI) ----
        "applied": {
            "from_date": p["from_date"],
            "to_date": p["to_date"],
            "event_filters": p["event_filters"],
            "session_filter": p["session_filter"],
            "regime": p["regime_filter"],
        },
        # ---- data provenance ----
        "data_source": data_source,
        "anchor_meta": p["anchor_meta"],
        # ---- honesty layer ----
        "costs": {
            "include_costs": p["include_costs"],
            "slippage_pct": p["slippage_pct"],
            "brokerage_per_order": p["brokerage_per_order"],
            "total_charges": round(total_charges, 2),
            "gross_pnl": round(gross_pnl_total, 2),
            "net_pnl": round(equity - p["capital"], 2),
            "assumptions": describe_assumptions(p["slippage_pct"], p["brokerage_per_order"]),
        },
        "option_price_source": src_counts,
        "breakout_reference": "opening_range" if p["use_opening_range"] else "prev_candle",
        "warnings": warnings,
    }
