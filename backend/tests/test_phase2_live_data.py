"""Phase 2-6 validation tests: live signal pipeline + price cache + resolver.

Run from /app/backend with: pytest tests/test_phase2_live_data.py -v
"""
import os
import asyncio
import importlib
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

import pandas as pd
import pytest

import database
import price_cache
import market_data
from instruments import get_instrument, NIFTY, SENSEX, INSTRUMENTS
import strategy


# ---------- helpers ----------

@pytest.fixture(autouse=True, scope="module")
def _init_db():
    database.init_db()
    return database.get_db()


async def _clear_cache():
    db = database.get_db()
    await db.price_cache.delete_many({})


# =========================================================================
# 1. instrument_token presence — pre-condition for live historical
# =========================================================================

def test_instrument_tokens_present():
    assert NIFTY.instrument_token == 256265
    assert SENSEX.instrument_token == 265
    for name, cfg in INSTRUMENTS.items():
        assert cfg.instrument_token > 0, f"missing instrument_token for {name}"


# =========================================================================
# 2. Synthetic anchor injection — proves the 22000/73000 stale-anchor bug fix
# =========================================================================

def test_synthetic_respects_anchor_price():
    from synthetic import generate_underlying
    custom_anchor = 25500.0
    df = generate_underlying(NIFTY, days=3, seed=99, anchor_price=custom_anchor)
    first_open = float(df["open"].iloc[0])
    # The synthetic walk seeds from anchor_price; first candle open should be within ±2% of it
    assert abs(first_open - custom_anchor) / custom_anchor < 0.02, (
        f"first_open={first_open} but anchor was {custom_anchor}"
    )


def test_synthetic_without_anchor_uses_config_base():
    from synthetic import generate_underlying
    df = generate_underlying(NIFTY, days=3, seed=99)
    first_open = float(df["open"].iloc[0])
    assert abs(first_open - NIFTY.base_price) / NIFTY.base_price < 0.02


# =========================================================================
# 3. Resolver — LIVE → CACHE → CONFIG → DEFAULT
# =========================================================================

@pytest.mark.asyncio
async def test_resolver_falls_through_to_config_when_no_live_no_cache():
    await _clear_cache()
    with patch("price_cache._live_spot_sync", return_value=None):
        result = await price_cache.resolve_anchor_price(NIFTY)
    assert result["source"] == "CONFIG"
    assert result["price"] == NIFTY.base_price


@pytest.mark.asyncio
async def test_resolver_uses_cache_when_no_live():
    await _clear_cache()
    await price_cache.update_cached_spot("NIFTY 50", 24105.75, "LIVE")
    with patch("price_cache._live_spot_sync", return_value=None):
        result = await price_cache.resolve_anchor_price(NIFTY)
    assert result["source"] == "CACHE"
    assert result["price"] == pytest.approx(24105.75)


@pytest.mark.asyncio
async def test_resolver_prefers_live_and_writes_through_cache():
    await _clear_cache()
    with patch("price_cache._live_spot_sync", return_value=24222.5):
        result = await price_cache.resolve_anchor_price(NIFTY)
    assert result["source"] == "LIVE"
    assert result["price"] == pytest.approx(24222.5)
    # cache should now contain that value
    cached = await price_cache.get_cached_spot("NIFTY 50")
    assert cached is not None and cached["price"] == pytest.approx(24222.5)
    assert cached["source"] == "LIVE"


@pytest.mark.asyncio
async def test_resolver_vix_chain():
    await _clear_cache()
    # no live → no cache → DEFAULT
    with patch("price_cache._live_vix_sync", return_value=None):
        r1 = await price_cache.resolve_vix()
    assert r1["source"] == "DEFAULT"
    assert r1["price"] == 14.0
    # live path writes through
    with patch("price_cache._live_vix_sync", return_value=16.42):
        r2 = await price_cache.resolve_vix()
    assert r2["source"] == "LIVE"
    assert r2["price"] == pytest.approx(16.42)


# =========================================================================
# 4. market_data.get_market_data — LIVE when broker connected, SYNTHETIC otherwise
# =========================================================================

def _fake_kite_candles(n=80):
    """Synthesize a Kite-shaped response: list of dicts with date/open/high/low/close/volume."""
    base = datetime.now() - timedelta(minutes=15 * n)
    return [
        {
            "date": base + timedelta(minutes=15 * i),
            "open": 24000 + i, "high": 24010 + i, "low": 23990 + i,
            "close": 24005 + i, "volume": 1000 + i * 10,
        }
        for i in range(n)
    ]


def test_get_market_data_synthetic_when_disconnected():
    fake_broker = MagicMock()
    fake_broker.is_connected.return_value = False
    with patch("market_data._live_15min_candles", return_value=None):
        df, source = market_data.get_market_data(NIFTY, days=3, anchor_price=24000)
    assert source == "SYNTHETIC"
    assert not df.empty


def test_get_market_data_live_when_kite_returns_candles():
    fake_df = pd.DataFrame(_fake_kite_candles())
    fake_df["ts"] = pd.to_datetime(fake_df["date"])
    fake_df["regime"] = "live"
    fake_df["vix"] = 14.0
    fake_df["date"] = [t.date().isoformat() for t in fake_df["ts"]]
    fake_df = fake_df.set_index(pd.DatetimeIndex(fake_df["ts"]))
    with patch("market_data._live_15min_candles", return_value=fake_df):
        df, source = market_data.get_market_data(NIFTY, days=3)
    assert source == "LIVE"
    assert len(df) >= 5


# =========================================================================
# 5. compute_current_signal carries source through the pipeline
# =========================================================================

def test_compute_current_signal_reports_synthetic_source():
    cfg_dict = {"ema_period": 20, "volume_multiplier": 1.5, "adx_min": 20, "vix_min": 13.0}
    payload = strategy.compute_current_signal(NIFTY, cfg_dict, anchor_price=24105.0)
    assert payload["source"] == "SYNTHETIC"
    # ATM must derive from the anchored synthetic walk — NOT stale 22000
    assert 23500 < payload["spot"] < 24700, f"spot {payload['spot']} drifted too far from anchor"
    assert payload["atm_strike"] == round(payload["spot"] / 50) * 50


def test_compute_current_signal_reports_live_source_when_present():
    fake = pd.DataFrame(_fake_kite_candles(100))
    fake["ts"] = pd.to_datetime(fake["date"])
    fake["regime"] = "live"
    fake["vix"] = 14.0
    fake["date"] = [t.date().isoformat() for t in fake["ts"]]
    fake = fake.set_index(pd.DatetimeIndex(fake["ts"]))
    with patch("market_data._live_15min_candles", return_value=fake):
        cfg_dict = {"ema_period": 20, "volume_multiplier": 1.5, "adx_min": 20, "vix_min": 13.0}
        payload = strategy.compute_current_signal(NIFTY, cfg_dict)
    assert payload["source"] == "LIVE"
    assert payload["bars_evaluated"] >= 50


# =========================================================================
# 6. No stale 22000/73000 literals leak outside instruments.py / price_cache emergency floor
# =========================================================================

def test_no_stale_hardcoded_anchors_outside_allowed_files():
    """Numeric literals 22000 / 73000 must only appear in instruments.py (config defaults)
    and price_cache.py (emergency floor). Comments / docstrings mentioning the numbers
    are excluded."""
    import pathlib, re
    backend_root = pathlib.Path(__file__).parent.parent
    allowed = {"instruments.py", "price_cache.py"}
    # match a bare number, NOT preceded by # or ' or " or inside docstring lines
    num_re = re.compile(r"(?<![\d.\w])(22000|73000)(?![\d.\w])")
    offenders = []
    for py in backend_root.rglob("*.py"):
        if py.name in allowed or "tests" in py.parts or "__pycache__" in py.parts:
            continue
        for ln, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            # skip comments and full-line strings
            if stripped.startswith("#"):
                continue
            # strip inline comment
            code_part = stripped.split("#", 1)[0]
            for m in num_re.finditer(code_part):
                offenders.append(f"{py.name}:{ln}:{m.group(0)}")
    assert not offenders, f"Stale anchor literals found in code: {offenders}"


# =========================================================================
# 7. /api/status integration smoke (uses live FastAPI app)
# =========================================================================

@pytest.mark.asyncio
async def test_status_endpoint_returns_traceable_spots():
    from httpx import AsyncClient, ASGITransport
    import server
    async with AsyncClient(transport=ASGITransport(app=server.app), base_url="http://test") as ac:
        r = await ac.get("/api/status")
    assert r.status_code == 200
    d = r.json()["data"]
    assert "spots" in d
    for k in ("NIFTY 50", "SENSEX", "VIX"):
        assert k in d["spots"]
        assert d["spots"][k]["source"] in ("LIVE", "CACHE", "CONFIG", "DEFAULT")
    # backwards-compat flat fields still present
    assert "nifty_spot" in d and "sensex_spot" in d and "vix" in d


@pytest.mark.asyncio
async def test_signal_endpoint_returns_source_and_anchor():
    from httpx import AsyncClient, ASGITransport
    import server
    async with AsyncClient(transport=ASGITransport(app=server.app), base_url="http://test") as ac:
        r = await ac.get("/api/signal")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["source"] in ("LIVE", "SYNTHETIC")
    assert d["anchor"]["source"] in ("LIVE", "CACHE", "CONFIG", "DEFAULT")
    assert d["vix_anchor"]["source"] in ("LIVE", "CACHE", "DEFAULT")
