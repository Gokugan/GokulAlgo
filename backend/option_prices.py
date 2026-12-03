"""Option premium providers: real Kite quotes where possible, honest modelled
fallback where not.

Two consumers:
  - scheduler (paper/live tick): needs ONE current premium for a contract
  - backtest: needs a 15-min premium series for one contract on one past day

Every price carries a source tag:
  "LIVE"             - real Kite LTP quote right now
  "KITE_HISTORICAL"  - real Kite historical 15-min option candles
  "MODELLED"         - the crude intrinsic+extrinsic formula (synthetic.py)

The MODELLED fallback exists so the app still functions without Kite, but it
is never silent: callers must surface the source alongside every premium.

Known limitation (backtest): Kite's instrument dump only lists contracts that
are alive TODAY. Tokens for expired weekly contracts are not in the dump, so
historical option candles can only be fetched for contracts whose tokens are
already known (e.g. the current week). Backtests over older dates therefore
fall back to MODELLED premiums day by day, and the backtest result reports
how many days were modelled. We do not fake precision we do not have.
"""
from __future__ import annotations
import json
import logging
import os
from datetime import datetime, time
from pathlib import Path
from typing import Optional
import pandas as pd
import pytz

from instruments import InstrumentConfig, option_symbol
from synthetic import option_premium_from_underlying

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")

_STATE_DIR = Path(os.environ.get("STATE_DIR", Path(__file__).parent / "state"))


# ---------------------------------------------------------------------------
# live quote (paper/live tick path)
# ---------------------------------------------------------------------------

def get_live_option_premium(cfg: InstrumentConfig, strike: int, opt_type: str,
                            expiry) -> Optional[tuple[float, str]]:
    """Return (premium, "LIVE") from a real Kite LTP quote, or None if the
    broker is unavailable / the quote fails. Caller falls back to MODELLED."""
    try:
        from broker import get_broker
        broker = get_broker()
        if not broker.is_connected():
            return None
        symbol = f"{cfg.options_exchange}:{option_symbol(cfg, strike, opt_type, expiry)}"
        data = broker.ltp([symbol])
        price = float(data[symbol]["last_price"])
        if price <= 0:
            return None
        return price, "LIVE"
    except Exception as e:
        logger.warning("[OPTION_LTP] live premium failed for %s %s%s: %s",
                       cfg.name, strike, opt_type, e)
        return None


def modelled_premium(spot: float, strike: int, opt_type: str, vix: float) -> tuple[float, str]:
    """The old crude formula, kept as an explicit, labelled fallback."""
    price = float(option_premium_from_underlying(
        pd.Series([spot]), strike, opt_type, vix
    ).iloc[0])
    return price, "MODELLED"


# ---------------------------------------------------------------------------
# historical series (backtest path)
# ---------------------------------------------------------------------------

class ModelledOptionSeries:
    """Per-trade premium series from the crude formula. Source-tagged."""
    source = "MODELLED"

    def __init__(self, strike: int, opt_type: str, vix: float):
        self.strike = strike
        self.opt_type = opt_type
        self.vix = vix

    def price_at(self, ts, spot: float, vix: Optional[float] = None) -> Optional[float]:
        return float(option_premium_from_underlying(
            pd.Series([spot]), self.strike, self.opt_type, vix if vix is not None else self.vix
        ).iloc[0])


class HistoricalOptionSeries:
    """Per-trade premium series from real Kite 15-min option candles.

    price_at returns the close of the candle at ts (or the latest candle
    within 30 minutes before ts). Returns None when no candle covers ts;
    the caller then falls back to the modelled price for that tick.
    """
    source = "KITE_HISTORICAL"

    def __init__(self, candles: pd.DataFrame):
        # candles: DataFrame indexed by ts with at least a "close" column
        self._closes = candles["close"].sort_index()

    def price_at(self, ts, spot: float = 0.0, vix: Optional[float] = None) -> Optional[float]:
        idx = self._closes.index
        eligible = idx[idx <= ts]
        if len(eligible) == 0:
            return None
        last = eligible[-1]
        if (pd.Timestamp(ts) - pd.Timestamp(last)) > pd.Timedelta(minutes=30):
            return None
        return float(self._closes.loc[last])


class KiteOptionData:
    """Fetches historical option candles via Kite.

    Handles instrument-token lookup from the exchange dump (cached on disk
    for the day) and returns HistoricalOptionSeries per contract-day.
    Returns None whenever real data cannot be obtained - never fabricates.
    """

    def __init__(self, broker=None, cache_dir: Optional[Path] = None):
        if broker is None:
            from broker import get_broker
            broker = get_broker()
        self.broker = broker
        self.cache_dir = Path(cache_dir) if cache_dir else _STATE_DIR

    def _instruments(self, exchange: str) -> list[dict]:
        """Today's instrument dump for the exchange, cached on disk per day."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file = self.cache_dir / f"instruments_{exchange}_{datetime.now(IST).date().isoformat()}.json"
        if cache_file.exists():
            try:
                return json.loads(cache_file.read_text())
            except Exception:
                pass
        dump = self.broker._kite.instruments(exchange)  # list of dicts
        # keep only what we need; datetimes are not JSON-safe
        slim = [
            {"tradingsymbol": d["tradingsymbol"], "instrument_token": d["instrument_token"]}
            for d in dump
        ]
        try:
            cache_file.write_text(json.dumps(slim))
        except Exception as e:
            logger.warning("[OPTION_HIST] instrument cache write failed: %s", e)
        return slim

    def find_option_token(self, cfg: InstrumentConfig, strike: int, opt_type: str,
                          expiry) -> Optional[int]:
        """Token for the contract, or None. NOTE: the dump lists contracts
        alive today only - expired weekly contracts are not found here."""
        symbol = option_symbol(cfg, strike, opt_type, expiry)
        try:
            for row in self._instruments(cfg.options_exchange):
                if row["tradingsymbol"] == symbol:
                    return int(row["instrument_token"])
        except Exception as e:
            logger.warning("[OPTION_HIST] instrument lookup failed for %s: %s", symbol, e)
        return None

    def day_series(self, cfg: InstrumentConfig, strike: int, opt_type: str,
                   expiry, day) -> Optional[HistoricalOptionSeries]:
        """Real 15-min option candles for one contract on one day, or None."""
        token = self.find_option_token(cfg, strike, opt_type, expiry)
        if token is None:
            return None
        from_dt = IST.localize(datetime.combine(day, time(9, 15)))
        to_dt = IST.localize(datetime.combine(day, time(15, 30)))
        try:
            raw = self.broker.historical(token, from_dt, to_dt, interval="15minute")
        except Exception as e:
            logger.warning("[OPTION_HIST] candle fetch failed (token=%s day=%s): %s", token, day, e)
            return None
        if not raw:
            return None
        df = pd.DataFrame(raw).rename(columns={"date": "ts"})
        df["ts"] = pd.to_datetime(df["ts"])
        if "close" not in df.columns:
            return None
        df = df.sort_values("ts").set_index(pd.DatetimeIndex(df["ts"]))
        return HistoricalOptionSeries(df)


def get_option_data(cfg: InstrumentConfig) -> Optional[KiteOptionData]:
    """Return a KiteOptionData if the broker is connected, else None."""
    try:
        from broker import get_broker
        broker = get_broker()
        if not broker.is_connected():
            return None
        return KiteOptionData(broker)
    except Exception as e:
        logger.warning("[OPTION_HIST] unavailable: %s", e)
        return None
