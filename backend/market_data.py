"""Unified market-data fetcher.

Hierarchy:
  1. Kite historical 15-min candles (if broker connected and instrument_token present)
     - Chunked under Kite's 200-day per-call limit for 15-min interval
     - Historical INDIA VIX series merged per day (falls back to current VIX)
     - Per-day regime classified from intraday price action + VIX
  2. Synthetic generator anchored to the supplied price (so the simulated walk
     starts from realistic levels instead of stale `cfg.base_price`)

Always returns (df, source) where source in {LIVE, SYNTHETIC}.
Live-data rows are normalised to match the synthetic schema so downstream
indicator + strategy code is source-agnostic.
"""
from __future__ import annotations
import logging
from datetime import datetime, timedelta
from typing import Optional, Tuple, Dict, List
import pandas as pd
import pytz

from instruments import InstrumentConfig
from synthetic import generate_underlying

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")

# Kite limits: 15-min ≤ 200 days; 'day' ≤ 2000 days. Keep margin.
_KITE_15MIN_CHUNK_DAYS = 180
_KITE_DAY_CHUNK_DAYS = 1500
INDIA_VIX_TOKEN = 264969  # NSE: INDIA VIX (well-known instrument_token)


# ---------------- internal helpers ----------------

def _chunked_historical(broker, token: int, days: int, interval: str,
                        chunk_size: int) -> Optional[List[dict]]:
    """Fetch historical data in chunks staying under Kite's per-call window.
    Returns list of dicts in chronological order; None on total failure."""
    chunks: List[dict] = []
    to_dt = datetime.now(IST)
    remaining = days
    while remaining > 0:
        chunk_days = min(remaining, chunk_size)
        from_dt = to_dt - timedelta(days=chunk_days)
        try:
            raw = broker.historical(
                instrument_token=token, from_dt=from_dt, to_dt=to_dt, interval=interval,
            )
            if raw:
                chunks.extend(raw)
        except Exception as e:
            logger.warning("[LIVE_DATA] chunk %s..%s failed: %s", from_dt.date(), to_dt.date(), e)
            # if we have *some* data, return what we got; otherwise abort
            return chunks if chunks else None
        to_dt = from_dt - timedelta(seconds=1)
        remaining -= chunk_days
    return chunks if chunks else None


def _fetch_historical_vix(days: int) -> Dict[str, float]:
    """Returns {date_iso: vix_close} from Kite daily INDIA VIX series.
    Empty dict on failure (caller falls back to current VIX)."""
    try:
        from broker import get_broker
        broker = get_broker()
        if not broker.is_connected():
            return {}
        raw = _chunked_historical(broker, INDIA_VIX_TOKEN, days, "day", _KITE_DAY_CHUNK_DAYS)
        if not raw:
            return {}
        out: Dict[str, float] = {}
        for row in raw:
            d = row.get("date")
            iso = d.date().isoformat() if hasattr(d, "date") else str(d)[:10]
            try:
                out[iso] = float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
        logger.info("[LIVE_DATA] historical VIX merged (%d daily rows)", len(out))
        return out
    except Exception as e:
        logger.warning("[LIVE_DATA] historical VIX fetch failed: %s", e)
        return {}


def _classify_regime_for_day(day_df: pd.DataFrame, day_vix: float) -> str:
    """Heuristic per-day regime classification matching the synthetic generator's
    three buckets: trending / sideways / high_vix.

    Rules (in order):
      1. VIX > 18                                  → high_vix
      2. intraday range < 0.5% of opening price    → sideways
      3. otherwise                                  → trending
    """
    if day_vix > 18:
        return "high_vix"
    if len(day_df) < 2:
        return "sideways"
    try:
        daily_high = float(day_df["high"].max())
        daily_low = float(day_df["low"].min())
        daily_open = float(day_df["open"].iloc[0])
        if daily_open <= 0:
            return "sideways"
        pct_range = (daily_high - daily_low) / daily_open * 100.0
        return "sideways" if pct_range < 0.5 else "trending"
    except Exception:
        return "trending"


# ---------------- LIVE path ----------------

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

        raw = _chunked_historical(
            broker, cfg.instrument_token, days + 4, "15minute", _KITE_15MIN_CHUNK_DAYS,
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
        df = df.sort_values("ts").drop_duplicates(subset=["ts"], keep="first").reset_index(drop=True)
        df["date"] = [t.date().isoformat() for t in df["ts"]]

        # merge historical VIX (per day); fallback to current VIX where missing
        vix_map = _fetch_historical_vix(days + 4)
        fallback_vix = safe_vix() or 14.0
        df["vix"] = df["date"].map(lambda d: vix_map.get(d, fallback_vix))

        # classify regime per day
        regime_map: Dict[str, str] = {}
        for day, day_df in df.groupby("date"):
            day_vix = float(day_df["vix"].iloc[0])
            regime_map[day] = _classify_regime_for_day(day_df, day_vix)
        df["regime"] = df["date"].map(regime_map)

        df = df.set_index(pd.DatetimeIndex(df["ts"]))
        logger.info("[LIVE_DATA] Using Kite historical candles for %s (%d bars, %s → %s)",
                    cfg.name, len(df), df.index[0], df.index[-1])
        return df
    except Exception as e:
        logger.warning("[LIVE_DATA] fetch failed for %s: %s — falling back to synthetic", cfg.name, e)
        return None


# ---------------- public API ----------------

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
        (DataFrame, source_string)  where source_string in {"LIVE", "SYNTHETIC"}
    """
    live = _live_15min_candles(cfg, days)
    if live is not None and len(live) >= 5:
        return live, "LIVE"

    logger.info("[SYNTHETIC_FALLBACK] Kite unavailable for %s — generating synthetic 15-min OHLCV", cfg.name)
    df = generate_underlying(cfg, days=days, seed=seed, anchor_price=anchor_price)
    return df, "SYNTHETIC"
