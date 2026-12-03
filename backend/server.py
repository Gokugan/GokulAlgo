"""ORB Strategy Lab — FastAPI backend."""
import os
import logging
from pathlib import Path
from datetime import datetime, timedelta, time
from typing import Optional
import pytz

from fastapi import FastAPI, APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

# Local imports (after env load)
from database import init_db, get_db, get_config, update_config, ensure_default_config, insert_trade, list_trades, list_daily_stats, upsert_daily_stats  # noqa: E402
from instruments import INSTRUMENTS, get_instrument, instrument_summary  # noqa: E402
from broker import get_broker, safe_spot, safe_vix, NotConnectedError, TokenExpiredError  # noqa: E402
from price_cache import resolve_anchor_price, resolve_vix  # noqa: E402
from strategy import compute_current_signal  # noqa: E402
from backtest import run_backtest  # noqa: E402
from scheduler import get_runner  # noqa: E402

IST = pytz.timezone("Asia/Kolkata")
logger = logging.getLogger(__name__)
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

app = FastAPI(title="ORB Strategy Lab")
api = APIRouter(prefix="/api")


# ---------- helpers ----------

def ok(data=None) -> dict:
    return {"success": True, "data": data, "error": None}


def fail(message: str, status: int = 400):
    return JSONResponse(status_code=status, content={"success": False, "data": None, "error": message})


def market_open_now() -> bool:
    now = datetime.now(IST)
    if now.weekday() >= 5:
        return False
    return time(9, 15) <= now.time() <= time(15, 30)


def next_market_open() -> str:
    now = datetime.now(IST)
    candidate = now.replace(hour=9, minute=15, second=0, microsecond=0)
    if now.time() >= time(15, 30):
        candidate += timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    return candidate.isoformat()


# ---------- models ----------
class ConfigPatch(BaseModel):
    active_instrument: Optional[str] = None
    ema_period: Optional[int] = None
    volume_multiplier: Optional[float] = None
    adx_min: Optional[float] = None
    vix_min: Optional[float] = None
    sl_pct: Optional[float] = None
    tp_pct: Optional[float] = None
    max_trades_per_day: Optional[int] = None
    daily_loss_limit_pct: Optional[float] = None
    capital: Optional[float] = None
    risk_per_trade_pct: Optional[float] = None
    entry_start: Optional[str] = None
    entry_end: Optional[str] = None
    hard_exit_time: Optional[str] = None
    paper_trade: Optional[bool] = None
    kite_api_key: Optional[str] = None
    kite_api_secret: Optional[str] = None
    use_opening_range: Optional[bool] = None
    opening_range_minutes: Optional[int] = None
    slippage_pct: Optional[float] = None
    brokerage_per_order: Optional[float] = None


class LoginPayload(BaseModel):
    request_token: str
    api_key: Optional[str] = None
    api_secret: Optional[str] = None


class BacktestPayload(BaseModel):
    instrument: str = "NIFTY 50"
    ema_period: int = 20
    volume_multiplier: float = 1.5
    adx_min: float = 20
    vix_min: float = 13.0
    sl_pct: float = 12.0
    tp_pct: float = 20.0
    max_trades_per_day: int = 2
    capital: float = 100000.0
    risk_per_trade_pct: float = 1.5
    entry_start: str = "09:30"
    entry_end: str = "11:30"
    hard_exit_time: str = "15:00"
    period_days: int = 180
    regime: str = "all"
    seed: int = 7
    # ---- v2: institutional features ----
    from_date: Optional[str] = None        # YYYY-MM-DD
    to_date: Optional[str] = None
    event_filters: list[str] = []          # high_vix, low_vix, trending, sideways, bullish, bearish, expiry_week, gap_up, gap_down, dow_0..dow_4
    session_filter: Optional[str] = None   # all | morning | power_hour | exclude_lunch
    # ---- honesty layer ----
    include_costs: bool = True             # slippage + statutory charges deducted from P&L
    slippage_pct: float = 0.5              # per side, % of premium
    brokerage_per_order: float = 20.0
    use_opening_range: bool = True         # breakout vs the real 09:15-09:30 range
    opening_range_minutes: int = 15
    option_price_source: str = "auto"      # auto | modelled | kite


# ---------- routes ----------
@api.get("/health")
async def health():
    return ok({"status": "up", "time": datetime.now(IST).isoformat()})


@api.get("/instruments")
async def instruments_info():
    return ok({name: instrument_summary(name) for name in INSTRUMENTS})


@api.get("/config")
async def get_config_route():
    cfg = await get_config()
    # never leak secret
    cfg_safe = {**cfg}
    if cfg_safe.get("kite_api_secret"):
        cfg_safe["kite_api_secret"] = "•••••"
    return ok(cfg_safe)


@api.post("/config")
async def post_config(patch: ConfigPatch):
    data = {k: v for k, v in patch.model_dump().items() if v is not None}
    if "active_instrument" in data and data["active_instrument"] not in INSTRUMENTS:
        return fail(f"Unknown instrument {data['active_instrument']}")
    # also propagate kite key/secret to broker
    if "kite_api_key" in data or "kite_api_secret" in data:
        get_broker().set_credentials(
            api_key=data.get("kite_api_key"),
            api_secret=data.get("kite_api_secret"),
        )
    old_cfg = await get_config()
    new_cfg = await update_config(data)
    # if instrument switched, reset runner counters
    if data.get("active_instrument") and data["active_instrument"] != old_cfg.get("active_instrument"):
        await get_runner().force_reset_on_instrument_switch()
    safe = {**new_cfg}
    if safe.get("kite_api_secret"):
        safe["kite_api_secret"] = "•••••"
    return ok(safe)


@api.get("/status")
async def status():
    cfg = await get_config()
    broker = get_broker()
    connected = broker.is_connected()
    runner = get_runner()
    rs = runner.status()
    # Resolve all anchors via the unified resolver — no hardcoded fallbacks here.
    nifty_anchor = await resolve_anchor_price(get_instrument("NIFTY 50"))
    sensex_anchor = await resolve_anchor_price(get_instrument("SENSEX"))
    vix_anchor = await resolve_vix()
    return ok({
        "connected": connected,
        "paper_mode": bool(cfg.get("paper_trade", True)),
        # backwards-compatible flat fields
        "vix": vix_anchor["price"],
        "nifty_spot": nifty_anchor["price"],
        "sensex_spot": sensex_anchor["price"],
        # new traceable fields
        "vix_source": vix_anchor["source"],
        "spots": {
            "NIFTY 50": nifty_anchor,
            "SENSEX": sensex_anchor,
            "VIX": vix_anchor,
        },
        "active_instrument": cfg.get("active_instrument", "NIFTY 50"),
        "trades_today": rs["trades_today"],
        "daily_pnl": rs["daily_pnl"],
        "kill_switch": rs["kill_switch"],
        "strategy_running": rs["running"],
        "market_open": market_open_now(),
        "next_market_open": next_market_open(),
        "open_position": rs["open_position"],
        "last_tick_at": rs["last_tick_at"],
        "server_time_ist": datetime.now(IST).isoformat(),
    })


@api.get("/login")
async def login_url():
    broker = get_broker()
    try:
        url = broker.login_url()
        return ok({"login_url": url})
    except NotConnectedError as e:
        return fail(str(e))


@api.post("/login")
async def login(payload: LoginPayload):
    broker = get_broker()
    if payload.api_key or payload.api_secret:
        broker.set_credentials(api_key=payload.api_key, api_secret=payload.api_secret)
        # also persist to config (key only — never secret)
        await update_config({
            **({"kite_api_key": payload.api_key} if payload.api_key else {}),
            **({"kite_api_secret": payload.api_secret} if payload.api_secret else {}),
        })
    try:
        data = broker.generate_session(payload.request_token)
        return ok({"user_id": data.get("user_id"), "connected": True})
    except NotConnectedError as e:
        return fail(str(e))
    except TokenExpiredError as e:
        return fail(f"Token error: {e}")
    except Exception as e:
        return fail(f"Login failed: {e}")


@api.post("/start")
async def start_strategy():
    get_runner().start()
    return ok({"running": True})


@api.post("/stop")
async def stop_strategy():
    get_runner().stop()
    return ok({"running": False})


@api.get("/signal")
async def get_signal():
    cfg = await get_config()
    inst = get_instrument(cfg.get("active_instrument", "NIFTY 50"))
    # Resolve anchor before delegating to the (sync) signal engine.
    anchor = await resolve_anchor_price(inst)
    vix_anchor = await resolve_vix()
    payload = compute_current_signal(
        inst, cfg,
        vix_override=vix_anchor["price"],
        anchor_price=anchor["price"],
    )
    payload["anchor"] = anchor
    payload["vix_anchor"] = vix_anchor
    return ok(payload)


@api.get("/trades")
async def trades(
    date: Optional[str] = Query(None),
    instrument: Optional[str] = Query(None),
    limit: int = Query(500, ge=1, le=2000),
):
    q: dict = {}
    if date:
        q["date"] = date
    if instrument:
        q["instrument"] = instrument
    return ok(await list_trades(q, limit=limit))


@api.get("/trades/today")
async def trades_today():
    today = datetime.now(IST).date().isoformat()
    return ok(await list_trades({"date": today}))


@api.get("/stats/daily")
async def stats_daily(days: int = 60, instrument: Optional[str] = None):
    # aggregate from trades collection on the fly + merge with daily_stats persisted
    db = get_db()
    q: dict = {}
    if instrument:
        q["instrument"] = instrument
    cur = db.trades.find(q, {"_id": 0})
    by_date: dict = {}
    async for t in cur:
        key = (t["date"], t["instrument"])
        bucket = by_date.setdefault(key, {"date": t["date"], "instrument": t["instrument"],
                                            "trades_count": 0, "wins": 0, "losses": 0,
                                            "gross_pnl": 0.0, "net_pnl": 0.0})
        bucket["trades_count"] += 1
        bucket["net_pnl"] += t.get("pnl", 0)
        bucket["gross_pnl"] += t.get("pnl", 0)
        if t.get("pnl", 0) > 0:
            bucket["wins"] += 1
        else:
            bucket["losses"] += 1
    arr = sorted(by_date.values(), key=lambda x: x["date"], reverse=True)[:days]
    return ok(arr)


@api.post("/backtest")
async def backtest_route(payload: BacktestPayload):
    if payload.instrument not in INSTRUMENTS:
        return fail(f"Unknown instrument {payload.instrument}")
    inst = get_instrument(payload.instrument)
    # Resolve anchor first so the (sync) backtest engine can seed synthetic
    # fallbacks from the latest live/cached spot — never stale base_price.
    anchor = await resolve_anchor_price(inst)
    params = payload.model_dump()
    params["anchor_price"] = anchor["price"]
    params["anchor_meta"] = anchor
    result = run_backtest(params)
    # Surface anchor at the top level too for easy UI consumption
    result["anchor"] = anchor
    return ok(result)


# ---------- app wiring ----------
app.include_router(api)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def on_startup():
    init_db()
    await ensure_default_config()
    logger.info("ORB Strategy Lab backend started")


@app.on_event("shutdown")
async def on_shutdown():
    try:
        get_runner().stop()
    except Exception:
        pass
