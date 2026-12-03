"""MongoDB connection + model helpers for ORB Strategy Lab."""
import os
from datetime import datetime, timezone
from typing import Any, Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

_client: Optional[AsyncIOMotorClient] = None
_db: Optional[AsyncIOMotorDatabase] = None


def init_db() -> AsyncIOMotorDatabase:
    global _client, _db
    if _db is None:
        mongo_url = os.environ["MONGO_URL"]
        _client = AsyncIOMotorClient(mongo_url)
        _db = _client[os.environ["DB_NAME"]]
    return _db


def get_db() -> AsyncIOMotorDatabase:
    if _db is None:
        return init_db()
    return _db


def close_db():
    global _client
    if _client is not None:
        _client.close()


# ----- Default Config -----

DEFAULT_CONFIG = {
    "_id": "singleton",
    "active_instrument": "NIFTY 50",
    "ema_period": 20,
    "volume_multiplier": 1.5,
    "adx_min": 20,
    "vix_min": 13.0,
    "sl_pct": 12.0,
    "tp_pct": 20.0,
    "max_trades_per_day": 2,
    "daily_loss_limit_pct": 10.0,
    "capital": 100000.0,
    "risk_per_trade_pct": 1.5,
    "entry_start": "09:30",
    "entry_end": "11:30",
    "hard_exit_time": "15:00",
    "paper_trade": True,
    "kite_api_key": "",
    "kite_api_secret": "",
    # ---- honesty layer ----
    "use_opening_range": True,       # real 09:15-09:30 range as breakout reference
    "opening_range_minutes": 15,
    "slippage_pct": 0.5,             # per side, % of premium
    "brokerage_per_order": 20.0,     # flat Rs per executed order
}


async def ensure_default_config():
    db = get_db()
    existing = await db.config.find_one({"_id": "singleton"})
    if existing is None:
        await db.config.insert_one(DEFAULT_CONFIG.copy())


async def get_config() -> dict:
    db = get_db()
    cfg = await db.config.find_one({"_id": "singleton"})
    if cfg is None:
        await ensure_default_config()
        cfg = await db.config.find_one({"_id": "singleton"})
    cfg.pop("_id", None)
    return cfg


async def update_config(patch: dict) -> dict:
    db = get_db()
    # Strip immutable / unknown keys
    patch = {k: v for k, v in patch.items() if k in DEFAULT_CONFIG and k != "_id"}
    await db.config.update_one({"_id": "singleton"}, {"$set": patch}, upsert=True)
    return await get_config()


# ----- Trade helpers -----

def now_ist_iso() -> str:
    import pytz
    return datetime.now(pytz.timezone("Asia/Kolkata")).isoformat()


async def insert_trade(trade: dict) -> dict:
    db = get_db()
    if "id" not in trade:
        import uuid
        trade["id"] = str(uuid.uuid4())
    trade.setdefault("created_at", datetime.now(timezone.utc).isoformat())
    await db.trades.insert_one(trade)
    trade.pop("_id", None)
    return trade


async def list_trades(filter_query: dict | None = None, limit: int = 500) -> list[dict]:
    db = get_db()
    q = filter_query or {}
    cur = db.trades.find(q, {"_id": 0}).sort([("date", -1), ("entry_time", -1)]).limit(limit)
    return await cur.to_list(length=limit)


# ----- Daily stats helpers -----

async def upsert_daily_stats(stats: dict):
    db = get_db()
    key = {"date": stats["date"], "instrument": stats["instrument"]}
    await db.daily_stats.update_one(key, {"$set": stats}, upsert=True)


async def list_daily_stats(days: int = 60, instrument: str | None = None) -> list[dict]:
    db = get_db()
    q: dict[str, Any] = {}
    if instrument:
        q["instrument"] = instrument
    cur = db.daily_stats.find(q, {"_id": 0}).sort("date", -1).limit(days)
    return await cur.to_list(length=days)
