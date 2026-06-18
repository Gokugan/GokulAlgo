"""
Instrument configuration for ORB Strategy Lab.
Hardcoded constants per instrument - NEVER user-editable.
"""
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta
from typing import Dict
import pytz

IST = pytz.timezone("Asia/Kolkata")


@dataclass(frozen=True)
class InstrumentConfig:
    name: str                  # "NIFTY 50" or "SENSEX"
    underlying_exchange: str   # "NSE" / "BSE"
    options_exchange: str      # "NFO" / "BFO"
    underlying_symbol: str     # "NIFTY 50" / "SENSEX"
    option_name: str           # "NIFTY" / "SENSEX"
    lot_size: int
    strike_step: int
    expiry_weekday: int        # Mon=0..Sun=6
    expiry_label: str          # "Tuesday" / "Thursday"
    vix_symbol: str            # always NSE:INDIA VIX
    quote_symbol: str          # e.g. "NSE:NIFTY 50"
    instrument_token: int      # Kite numeric token for historical_data API
    base_price: float          # last-resort anchor for synthetic generator
    daily_range_pct: float
    # --- futures (front-month) — used by historical pipeline for volume-bearing data ---
    futures_name: str = ""     # "NIFTY" / "SENSEX" — matches `name` column in Kite instruments()
    futures_exchange: str = "" # "NFO" / "BFO"


NIFTY = InstrumentConfig(
    name="NIFTY 50",
    underlying_exchange="NSE",
    options_exchange="NFO",
    underlying_symbol="NIFTY 50",
    option_name="NIFTY",
    lot_size=65,
    strike_step=50,
    expiry_weekday=1,   # Tuesday
    expiry_label="Tuesday",
    vix_symbol="NSE:INDIA VIX",
    quote_symbol="NSE:NIFTY 50",
    instrument_token=256265,   # NIFTY 50 spot on NSE
    base_price=22000.0,
    daily_range_pct=0.008,
    futures_name="NIFTY",
    futures_exchange="NFO",
)

SENSEX = InstrumentConfig(
    name="SENSEX",
    underlying_exchange="BSE",
    options_exchange="BFO",
    underlying_symbol="SENSEX",
    option_name="SENSEX",
    lot_size=20,
    strike_step=100,
    expiry_weekday=3,   # Thursday
    expiry_label="Thursday",
    vix_symbol="NSE:INDIA VIX",
    quote_symbol="BSE:SENSEX",
    instrument_token=265,       # SENSEX spot on BSE
    base_price=73000.0,
    daily_range_pct=0.0075,
    futures_name="SENSEX",
    futures_exchange="BFO",
)

INSTRUMENTS: Dict[str, InstrumentConfig] = {
    "NIFTY 50": NIFTY,
    "SENSEX": SENSEX,
}


def get_instrument(name: str) -> InstrumentConfig:
    if name not in INSTRUMENTS:
        raise ValueError(f"Unknown instrument: {name}")
    return INSTRUMENTS[name]


def instrument_summary(name: str) -> dict:
    """Public, JSON-safe constants for an instrument."""
    cfg = get_instrument(name)
    d = asdict(cfg)
    return d


def next_expiry_for(cfg: InstrumentConfig, now: datetime | None = None) -> date:
    """Return the nearest upcoming expiry weekday for the instrument.
    If today IS the expiry day and time is past 15:00 IST, jump to next week.
    """
    now = now or datetime.now(IST)
    if now.tzinfo is None:
        now = IST.localize(now)
    today = now.date()
    target_dow = cfg.expiry_weekday
    days_ahead = (target_dow - today.weekday()) % 7
    if days_ahead == 0:
        # today is expiry day
        cutoff = IST.localize(datetime.combine(today, datetime.min.time()).replace(hour=15, minute=0))
        if now >= cutoff:
            days_ahead = 7
    return today + timedelta(days=days_ahead)


def next_tuesday(now: datetime | None = None) -> date:
    return next_expiry_for(NIFTY, now)


def next_thursday(now: datetime | None = None) -> date:
    return next_expiry_for(SENSEX, now)


def format_expiry(d: date) -> str:
    """Zerodha format like '23JAN25'."""
    return d.strftime("%d%b%y").upper()


def option_symbol(cfg: InstrumentConfig, strike: int, opt_type: str, expiry: date | None = None) -> str:
    """Build option trading symbol: NIFTY25JAN2522500CE / SENSEX25JAN2575000CE."""
    expiry = expiry or next_expiry_for(cfg)
    return f"{cfg.option_name}{format_expiry(expiry)}{strike}{opt_type}"


def atm_strike(cfg: InstrumentConfig, spot: float) -> int:
    return int(round(spot / cfg.strike_step) * cfg.strike_step)
