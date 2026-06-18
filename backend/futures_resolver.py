"""Front-month futures resolver for backtest historical data.

Kite Connect's `instruments(exchange)` dump exposes only currently-active
contracts (front month + ~2 next-cycle months). Historical OHLCV data is
still queryable for any historical instrument_token that we have on record,
so over time the cache will deepen.

This module:
  1. Fetches & caches the list of active FUT contracts per (name, exchange)
     with a 6-hour TTL.
  2. Computes per-contract calendar windows for a requested [from_dt, to_dt]
     range using the convention: contract C is front-month for the period
     (prev_contract.expiry, C.expiry], i.e. up to and including its own
     expiry date.
  3. Returns the chronological list of contracts that cover the range.

No back-adjustment is applied between rollovers (price-jump noise is a
known MVP limitation; logged on each roll). A `back_adjusted=False` flag
is included in the response so callers can surface this in the UI.
"""
from __future__ import annotations
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple
import pytz
import threading

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")

# In-memory cache: {(name, exchange): (fetched_at_utc_ts, [contracts])}
_CACHE: dict = {}
_CACHE_TTL_SEC = 6 * 3600
_LOCK = threading.Lock()


@dataclass(frozen=True)
class Contract:
    name: str             # "NIFTY"
    exchange: str         # "NFO"
    tradingsymbol: str    # "NIFTY26JUNFUT"
    instrument_token: int
    expiry: date
    lot_size: int


@dataclass(frozen=True)
class ContractWindow:
    contract: Contract
    window_start: datetime   # tz-aware IST, inclusive
    window_end: datetime     # tz-aware IST, inclusive (typically contract.expiry 15:30)


def _now_utc_ts() -> float:
    return datetime.utcnow().timestamp()


def refresh_contracts(broker, name: str, exchange: str) -> List[Contract]:
    """Force-fetch and cache. Raises on broker failure."""
    broker._ensure_kite()
    raw = broker._kite.instruments(exchange)
    contracts: List[Contract] = []
    for row in raw:
        if row.get("instrument_type") != "FUT":
            continue
        if row.get("name") != name:
            continue
        try:
            contracts.append(Contract(
                name=name,
                exchange=exchange,
                tradingsymbol=row["tradingsymbol"],
                instrument_token=int(row["instrument_token"]),
                expiry=row["expiry"] if isinstance(row["expiry"], date) else datetime.strptime(str(row["expiry"])[:10], "%Y-%m-%d").date(),
                lot_size=int(row.get("lot_size") or 0),
            ))
        except (KeyError, ValueError, TypeError) as e:
            logger.warning("[FUTURES] skipping malformed instrument row: %s (%s)", row, e)
    contracts.sort(key=lambda c: c.expiry)
    with _LOCK:
        _CACHE[(name, exchange)] = (_now_utc_ts(), contracts)
    logger.info("[FUTURES] cached %d %s/%s FUT contracts (expiries: %s)",
                len(contracts), name, exchange,
                [c.expiry.isoformat() for c in contracts])
    return contracts


def get_contracts(broker, name: str, exchange: str) -> List[Contract]:
    """Return cached contracts; refresh if stale. Returns [] on any failure."""
    with _LOCK:
        entry = _CACHE.get((name, exchange))
    if entry and (_now_utc_ts() - entry[0]) < _CACHE_TTL_SEC:
        return entry[1]
    try:
        return refresh_contracts(broker, name, exchange)
    except Exception as e:
        logger.warning("[FUTURES] refresh failed for %s/%s: %s", name, exchange, e)
        # return stale cache if any
        return entry[1] if entry else []


def front_month_windows(contracts: List[Contract], from_dt: datetime,
                        to_dt: datetime) -> List[ContractWindow]:
    """Slice [from_dt, to_dt] into per-contract front-month windows.

    Each contract C covers (prev_contract.expiry, C.expiry] in calendar terms.
    Windows are clamped to [from_dt, to_dt] and only included if non-empty.
    Times are normalised so window_end is 15:30 IST on the expiry day and
    window_start is 09:15 IST.
    """
    if not contracts or from_dt >= to_dt:
        return []
    contracts = sorted(contracts, key=lambda c: c.expiry)

    def _at(d: date, hh: int, mm: int) -> datetime:
        return IST.localize(datetime(d.year, d.month, d.day, hh, mm))

    out: List[ContractWindow] = []
    prev_expiry: Optional[date] = None
    for c in contracts:
        # contract window (calendar)
        if prev_expiry is None:
            # first known contract — use 60 days before its expiry as a sensible bound
            window_start_cal = _at(c.expiry - timedelta(days=60), 9, 15)
        else:
            # day after previous expiry
            window_start_cal = _at(prev_expiry + timedelta(days=1), 9, 15)
        window_end_cal = _at(c.expiry, 15, 30)
        # clamp
        ws = max(window_start_cal, from_dt)
        we = min(window_end_cal, to_dt)
        if ws < we:
            out.append(ContractWindow(contract=c, window_start=ws, window_end=we))
        prev_expiry = c.expiry
    return out


def coverage_summary(windows: List[ContractWindow], from_dt: datetime,
                     to_dt: datetime) -> dict:
    """Diagnostic — what % of requested range is covered by available contracts."""
    requested = max(1.0, (to_dt - from_dt).total_seconds())
    covered = sum((w.window_end - w.window_start).total_seconds() for w in windows)
    return {
        "requested_seconds": int(requested),
        "covered_seconds": int(covered),
        "covered_pct": round(covered / requested * 100, 2),
        "contracts": [w.contract.tradingsymbol for w in windows],
        "back_adjusted": False,
    }


def reset_cache_for_tests() -> None:
    """Test-only helper."""
    with _LOCK:
        _CACHE.clear()
