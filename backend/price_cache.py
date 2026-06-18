"""Price cache + anchor price resolver.

Resolution order (Phase 3-4 architecture):
  1. LIVE     — fresh broker.quote() spot price (also writes through cache)
  2. CACHE    — most recent persisted spot from price_cache collection
  3. CONFIG   — InstrumentConfig.base_price (instrument-specific seed)
  4. DEFAULT  — last-resort sentinel (identical to CONFIG today; kept distinct
                so a future deploy can override CONFIG per-environment without
                losing the emergency hardcoded floor)

No module outside this file should ever materialise 22000 / 73000 / 14.0 directly.
"""
from __future__ import annotations
import logging
from datetime import datetime, timezone
from typing import Optional

from database import get_db
from instruments import InstrumentConfig

logger = logging.getLogger(__name__)

# Final, last-resort floor (never delivered without a clear source="DEFAULT" tag)
_EMERGENCY_FLOOR = {
    "NIFTY 50": 22000.0,
    "SENSEX": 73000.0,
    "VIX": 14.0,
}


# --------------- read / write ---------------

async def get_cached_spot(symbol: str) -> Optional[dict]:
    """Return {symbol, price, source, updated_at} or None."""
    db = get_db()
    doc = await db.price_cache.find_one({"symbol": symbol}, {"_id": 0})
    return doc


async def update_cached_spot(symbol: str, price: float, source: str = "LIVE") -> None:
    db = get_db()
    payload = {
        "symbol": symbol,
        "price": float(price),
        "source": source,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.price_cache.update_one({"symbol": symbol}, {"$set": payload}, upsert=True)
    logger.info("[PRICE_CACHE] Updated %s=%.2f (source=%s)", symbol, price, source)


# --------------- resolution ---------------

def _live_spot_sync(cfg: InstrumentConfig) -> Optional[float]:
    """Sync wrapper for broker.safe_spot — imported lazily to avoid cycles."""
    try:
        from broker import safe_spot
        return safe_spot(cfg)
    except Exception as e:
        logger.warning("[PRICE_RESOLVER] safe_spot raised: %s", e)
        return None


def _live_vix_sync() -> Optional[float]:
    try:
        from broker import safe_vix
        return safe_vix()
    except Exception as e:
        logger.warning("[PRICE_RESOLVER] safe_vix raised: %s", e)
        return None


async def resolve_anchor_price(cfg: InstrumentConfig) -> dict:
    """Resolve spot anchor for an instrument with full traceability.

    Returns a dict: { symbol, price, source, updated_at }
    where source is one of: LIVE | CACHE | CONFIG | DEFAULT
    """
    symbol = cfg.name

    # 1. LIVE
    live = _live_spot_sync(cfg)
    if live and live > 0:
        await update_cached_spot(symbol, live, "LIVE")
        logger.info("[PRICE_RESOLVER] %s source=LIVE price=%.2f", symbol, live)
        return {
            "symbol": symbol,
            "price": float(live),
            "source": "LIVE",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    # 2. CACHE
    cached = await get_cached_spot(symbol)
    if cached and cached.get("price"):
        logger.info("[PRICE_RESOLVER] %s source=CACHE price=%.2f (cached_at %s)",
                    symbol, cached["price"], cached.get("updated_at"))
        return {
            "symbol": symbol,
            "price": float(cached["price"]),
            "source": "CACHE",
            "updated_at": cached.get("updated_at"),
        }

    # 3. CONFIG
    if cfg.base_price and cfg.base_price > 0:
        logger.info("[PRICE_RESOLVER] %s source=CONFIG price=%.2f", symbol, cfg.base_price)
        return {
            "symbol": symbol,
            "price": float(cfg.base_price),
            "source": "CONFIG",
            "updated_at": None,
        }

    # 4. DEFAULT (emergency floor)
    floor = _EMERGENCY_FLOOR.get(symbol, 0.0)
    logger.warning("[PRICE_RESOLVER] %s source=DEFAULT price=%.2f (no other source available)", symbol, floor)
    return {
        "symbol": symbol,
        "price": floor,
        "source": "DEFAULT",
        "updated_at": None,
    }


async def resolve_vix() -> dict:
    """VIX has the same source ladder, but no per-instrument config — uses constants."""
    live = _live_vix_sync()
    if live and live > 0:
        await update_cached_spot("VIX", live, "LIVE")
        return {"symbol": "VIX", "price": float(live), "source": "LIVE",
                "updated_at": datetime.now(timezone.utc).isoformat()}
    cached = await get_cached_spot("VIX")
    if cached and cached.get("price"):
        return {"symbol": "VIX", "price": float(cached["price"]), "source": "CACHE",
                "updated_at": cached.get("updated_at")}
    return {"symbol": "VIX", "price": _EMERGENCY_FLOOR["VIX"], "source": "DEFAULT", "updated_at": None}
