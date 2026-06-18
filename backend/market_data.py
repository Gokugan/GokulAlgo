"""Unified market-data fetcher.

Hierarchy:
  1. Kite historical 15-min candles (if broker connected and instrument_token present)
  2. Synthetic generator anchored to the supplied price (so the simulated walk
     starts from realistic levels instead of stale `cfg.base_price`)

Always returns (df, source) where source ∈ {LIVE, SYNTHETIC}.
Live-data rows are normalised to match the synthetic schema so downstream
indicator + strategy code is source-agnostic.
"""
from __future__ import annotations
import logging
from datetime import datetime, timedelta
from typing import Optional, Tuple
import pandas as pd
import pytz

from instruments import InstrumentConfig
from synthetic import generate_underlying

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")


def _live_15min_candles(cfg: InstrumentConfig, days: int) -> Optional[pd.DataFrame]:
    """Try to fetch live historical candles via Kite. Returns None on any failure."""
    try:
        from broker import get_broker, safe_vix
        broker = get_broker()
        if not broker.is_connected():
            return None
        if not getattr(cfg, "instrument_token", 0):
            logger.warning("[LIVE_DATA] No instrument_token for %s; skipping live fetch", cfg.name)
            return None

        to_dt = datetime.now(IST)
        # add buffer for non-trading days; Kite returns empty for weekends
        from_dt = to_dt - timedelta(days=max(days + 4, 5))
        raw = broker.historical(
            instrument_token=cfg.instrument_token,
            from_dt=from_dt,
            to_dt=to_dt,
            interval="15minute",
        )
        if not raw:
            logger.warning("[LIVE_DATA] empty historical response for %s", cfg.name)
            return None

        df = pd.DataFrame(raw)
        if df.empty:
            return None
        # Kite returns: date, open, high, low, close, volume
        df = df.rename(columns={"date": "ts"})
        df["ts"] = pd.to_datetime(df["ts"])
        # ensure all required cols
        for col in ("open", "high", "low", "close", "volume"):
            if col not in df.columns:
                logger.warning("[LIVE_DATA] missing column %s; aborting", col)
                return None

        # normalise to the synthetic schema (regime / vix / date)
        cur_vix = safe_vix() or 14.0
        df["vix"] = cur_vix
        df["regime"] = "live"
        df["date"] = [t.date().isoformat() for t in df["ts"]]
        df = df.set_index(pd.DatetimeIndex(df["ts"]))
        logger.info("[LIVE_DATA] Using Kite historical candles for %s (%d bars, %s → %s)",
                    cfg.name, len(df), df.index[0], df.index[-1])
        return df
    except Exception as e:
        logger.warning("[LIVE_DATA] fetch failed for %s: %s — falling back to synthetic", cfg.name, e)
        return None


def get_market_data(cfg: InstrumentConfig, days: int = 3, anchor_price: Optional[float] = None,
                    seed: Optional[int] = None) -> Tuple[pd.DataFrame, str]:
    """Primary data source for both live signals and backtests.

    Args:
        cfg: instrument configuration
        days: trading days of history to fetch / generate
        anchor_price: if provided, synthetic fallback seeds its random walk here
                      (preventing stale base-price drift). Ignored when live data succeeds.
        seed: rng seed for synthetic reproducibility

    Returns:
        (DataFrame, source_string)  where source_string ∈ {"LIVE", "SYNTHETIC"}
    """
    live = _live_15min_candles(cfg, days)
    if live is not None and len(live) >= 5:
        return live, "LIVE"

    logger.info("[SYNTHETIC_FALLBACK] Kite unavailable for %s — generating synthetic 15-min OHLCV", cfg.name)
    df = generate_underlying(cfg, days=days, seed=seed, anchor_price=anchor_price)
    return df, "SYNTHETIC"
