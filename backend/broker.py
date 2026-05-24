"""Zerodha Kite Connect wrapper.

Gracefully degrades:
- If no credentials → all calls raise NotConnectedError; caller uses synthetic data / paper mode.
- If TokenException → connection marked stale; UI prompts for re-login.
"""
from __future__ import annotations
import os
import logging
from datetime import datetime
from typing import Optional
import pytz

from instruments import InstrumentConfig, get_instrument

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class NotConnectedError(Exception):
    pass


class TokenExpiredError(Exception):
    pass


class KiteBroker:
    def __init__(self):
        self.api_key: str = os.environ.get("KITE_API_KEY", "")
        self.api_secret: str = os.environ.get("KITE_API_SECRET", "")
        self.access_token: str = os.environ.get("KITE_ACCESS_TOKEN", "")
        self._kite = None

    # ---------- session ----------
    def _ensure_kite(self):
        if not self.api_key:
            raise NotConnectedError("KITE_API_KEY not set")
        if self._kite is None:
            try:
                from kiteconnect import KiteConnect
                self._kite = KiteConnect(api_key=self.api_key)
            except Exception as e:
                raise NotConnectedError(f"kiteconnect import failed: {e}")
        if self.access_token:
            self._kite.set_access_token(self.access_token)

    def set_credentials(self, api_key: str = None, api_secret: str = None):
        if api_key:
            self.api_key = api_key
            os.environ["KITE_API_KEY"] = api_key
        if api_secret:
            self.api_secret = api_secret
            os.environ["KITE_API_SECRET"] = api_secret
        self._kite = None  # force re-init

    def login_url(self) -> str:
        self._ensure_kite()
        return self._kite.login_url()

    def generate_session(self, request_token: str) -> dict:
        self._ensure_kite()
        if not self.api_secret:
            raise NotConnectedError("KITE_API_SECRET not set")
        data = self._kite.generate_session(request_token, api_secret=self.api_secret)
        self.access_token = data["access_token"]
        os.environ["KITE_ACCESS_TOKEN"] = self.access_token
        # persist to .env (best-effort)
        self._persist_env("KITE_ACCESS_TOKEN", self.access_token)
        return {"user_id": data.get("user_id"), "access_token": self.access_token}

    def _persist_env(self, key: str, value: str):
        from pathlib import Path
        env_path = Path(__file__).parent / ".env"
        try:
            lines = []
            if env_path.exists():
                with env_path.open() as f:
                    lines = f.readlines()
            found = False
            for i, ln in enumerate(lines):
                if ln.startswith(f"{key}="):
                    lines[i] = f"{key}={value}\n"
                    found = True
                    break
            if not found:
                lines.append(f"{key}={value}\n")
            with env_path.open("w") as f:
                f.writelines(lines)
        except Exception as e:
            logger.warning("Could not persist env %s: %s", key, e)

    def is_connected(self) -> bool:
        if not self.api_key or not self.access_token:
            return False
        try:
            self._ensure_kite()
            _ = self._kite.profile()
            return True
        except Exception:
            return False

    # ---------- data ----------
    def quote(self, symbols: list[str]) -> dict:
        self._ensure_kite()
        try:
            return self._kite.quote(symbols)
        except Exception as e:
            msg = str(e).lower()
            if "token" in msg or "api" in msg:
                raise TokenExpiredError(str(e))
            raise

    def ltp(self, symbols: list[str]) -> dict:
        self._ensure_kite()
        try:
            return self._kite.ltp(symbols)
        except Exception as e:
            msg = str(e).lower()
            if "token" in msg or "api" in msg:
                raise TokenExpiredError(str(e))
            raise

    def historical(self, instrument_token: int, from_dt: datetime, to_dt: datetime, interval: str = "15minute") -> list[dict]:
        self._ensure_kite()
        return self._kite.historical_data(instrument_token, from_dt, to_dt, interval)

    # ---------- orders ----------
    def place_market_order(self, *, exchange: str, tradingsymbol: str, transaction_type: str, quantity: int) -> str:
        self._ensure_kite()
        try:
            return self._kite.place_order(
                variety=self._kite.VARIETY_REGULAR,
                exchange=exchange,
                tradingsymbol=tradingsymbol,
                transaction_type=transaction_type,  # "BUY" / "SELL"
                quantity=quantity,
                product=self._kite.PRODUCT_MIS,
                order_type=self._kite.ORDER_TYPE_MARKET,
            )
        except Exception as e:
            msg = str(e).lower()
            if "token" in msg:
                raise TokenExpiredError(str(e))
            raise


_broker: Optional[KiteBroker] = None


def get_broker() -> KiteBroker:
    global _broker
    if _broker is None:
        _broker = KiteBroker()
    return _broker


# ---------- safe quote helpers ----------

def safe_spot(cfg: InstrumentConfig) -> Optional[float]:
    """Return live spot if connected, else None."""
    broker = get_broker()
    try:
        if not broker.is_connected():
            return None
        q = broker.quote([cfg.quote_symbol])
        return float(q[cfg.quote_symbol]["last_price"])
    except Exception as e:
        logger.warning("safe_spot failed: %s", e)
        return None


def safe_vix() -> Optional[float]:
    broker = get_broker()
    try:
        if not broker.is_connected():
            return None
        q = broker.quote(["NSE:INDIA VIX"])
        return float(q["NSE:INDIA VIX"]["last_price"])
    except Exception as e:
        logger.warning("safe_vix failed: %s", e)
        return None
