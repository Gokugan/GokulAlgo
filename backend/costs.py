"""Realistic Indian index-option cost model.

Replaces the old "costs are ignored" P&L with a documented approximation of
what a retail F&O trader on Zerodha actually pays per round trip:

  - Slippage: applied to the fill price itself (worse fill on buy AND sell),
    configurable as a % of premium per side.
  - Brokerage: flat per executed order (Zerodha charges Rs 20 or 0.03%,
    whichever is lower; for typical option turnovers the Rs 20 cap binds,
    so we model a flat fee per order, buy + sell).
  - STT: 0.1% on the SELL side premium value (options, rate since Oct 2024).
  - Exchange transaction charges: % of premium turnover, both sides
    (NSE ~0.03503%, BSE ~0.0325%; approximate).
  - SEBI charges: Rs 10 per crore = 0.0001% of turnover, both sides.
  - GST: 18% on (brokerage + exchange txn + SEBI).
  - Stamp duty: 0.002% on the BUY side turnover.

These are approximations for strategy evaluation, not a tax statement.
Rates change; every number here is a parameter, and the breakdown is
returned per trade so nothing is hidden inside a single "charges" figure.
"""
from __future__ import annotations

# Approximate exchange transaction charge on option premium turnover (%)
EXCHANGE_TXN_PCT = {
    "NFO": 0.03503,   # NSE options
    "BFO": 0.0325,    # BSE options (approximate)
}

DEFAULT_SLIPPAGE_PCT = 0.5        # per side, % of premium
DEFAULT_BROKERAGE_PER_ORDER = 20.0
DEFAULT_STT_PCT = 0.1             # sell-side premium, options
DEFAULT_GST_PCT = 18.0
DEFAULT_SEBI_PCT = 0.0001         # Rs 10 per crore
DEFAULT_STAMP_DUTY_PCT = 0.002    # buy-side turnover


def apply_slippage(price: float, side: str, slippage_pct: float) -> float:
    """Return the fill price after adverse slippage.

    side="BUY"  -> you pay more than the quoted price
    side="SELL" -> you receive less than the quoted price
    """
    if slippage_pct <= 0:
        return round(float(price), 2)
    factor = 1.0 + slippage_pct / 100.0 if side == "BUY" else 1.0 - slippage_pct / 100.0
    return round(float(price) * factor, 2)


def round_trip_charges(*, buy_price: float, sell_price: float, qty: int,
                       exchange: str = "NFO",
                       brokerage_per_order: float = DEFAULT_BROKERAGE_PER_ORDER,
                       stt_pct: float = DEFAULT_STT_PCT,
                       gst_pct: float = DEFAULT_GST_PCT,
                       sebi_pct: float = DEFAULT_SEBI_PCT,
                       stamp_duty_pct: float = DEFAULT_STAMP_DUTY_PCT) -> dict:
    """Statutory + brokerage charges for one buy->sell option round trip.

    Prices should be the post-slippage fill prices. Returns a full breakdown
    plus "total".
    """
    buy_turnover = float(buy_price) * qty
    sell_turnover = float(sell_price) * qty
    turnover = buy_turnover + sell_turnover

    brokerage = 2.0 * float(brokerage_per_order)  # one buy order + one sell order
    stt = sell_turnover * stt_pct / 100.0
    txn_pct = EXCHANGE_TXN_PCT.get(exchange, EXCHANGE_TXN_PCT["NFO"])
    exchange_txn = turnover * txn_pct / 100.0
    sebi = turnover * sebi_pct / 100.0
    gst = (brokerage + exchange_txn + sebi) * gst_pct / 100.0
    stamp = buy_turnover * stamp_duty_pct / 100.0

    total = brokerage + stt + exchange_txn + sebi + gst + stamp
    return {
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange_txn": round(exchange_txn, 2),
        "sebi": round(sebi, 2),
        "gst": round(gst, 2),
        "stamp_duty": round(stamp, 2),
        "total": round(total, 2),
    }


def describe_assumptions(slippage_pct: float, brokerage_per_order: float) -> list[str]:
    """Plain-English list of the cost assumptions, for UI / report display."""
    return [
        f"Slippage {slippage_pct}% of premium per side (worse fill on entry and exit)",
        f"Brokerage Rs {brokerage_per_order:.0f} flat per order (buy + sell)",
        "STT 0.1% on sell-side premium (options)",
        "Exchange txn ~0.035% (NFO) / ~0.0325% (BFO) of premium turnover",
        "SEBI charges 0.0001% of turnover",
        "GST 18% on brokerage + txn + SEBI",
        "Stamp duty 0.002% on buy-side turnover",
        "Approximation for evaluation only; actual contract notes may differ",
    ]
