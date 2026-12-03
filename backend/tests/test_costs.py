"""Tests for the cost model: slippage direction, charge breakdown, net P&L."""
import pytest

from costs import (
    apply_slippage, round_trip_charges, describe_assumptions,
    DEFAULT_BROKERAGE_PER_ORDER,
)


class TestSlippage:
    def test_buy_fills_worse(self):
        assert apply_slippage(100.0, "BUY", 0.5) == pytest.approx(100.5)

    def test_sell_fills_worse(self):
        assert apply_slippage(100.0, "SELL", 0.5) == pytest.approx(99.5)

    def test_zero_slippage_is_passthrough(self):
        assert apply_slippage(123.45, "BUY", 0.0) == pytest.approx(123.45)
        assert apply_slippage(123.45, "SELL", 0.0) == pytest.approx(123.45)


class TestRoundTripCharges:
    def test_breakdown_sums_to_total(self):
        c = round_trip_charges(buy_price=100.0, sell_price=120.0, qty=65, exchange="NFO")
        parts = c["brokerage"] + c["stt"] + c["exchange_txn"] + c["sebi"] + c["gst"] + c["stamp_duty"]
        assert parts == pytest.approx(c["total"], abs=0.02)

    def test_brokerage_is_flat_two_orders(self):
        c = round_trip_charges(buy_price=100.0, sell_price=120.0, qty=65)
        assert c["brokerage"] == pytest.approx(2 * DEFAULT_BROKERAGE_PER_ORDER)

    def test_stt_on_sell_side_only(self):
        c = round_trip_charges(buy_price=100.0, sell_price=200.0, qty=100, brokerage_per_order=0.0)
        # STT 0.1% of sell turnover (200*100=20000) = 20.0
        assert c["stt"] == pytest.approx(20.0)

    def test_stamp_duty_on_buy_side_only(self):
        c = round_trip_charges(buy_price=100.0, sell_price=200.0, qty=100, brokerage_per_order=0.0)
        # 0.002% of buy turnover (100*100=10000) = 0.2
        assert c["stamp_duty"] == pytest.approx(0.2)

    def test_bfo_exchange_rate_used(self):
        nfo = round_trip_charges(buy_price=100.0, sell_price=100.0, qty=100, exchange="NFO")
        bfo = round_trip_charges(buy_price=100.0, sell_price=100.0, qty=100, exchange="BFO")
        assert bfo["exchange_txn"] < nfo["exchange_txn"]

    def test_charges_are_never_zero_or_negative(self):
        c = round_trip_charges(buy_price=50.0, sell_price=50.0, qty=65)
        assert c["total"] > 0

    def test_assumptions_are_documented(self):
        a = describe_assumptions(0.5, 20.0)
        assert any("Slippage" in s for s in a)
        assert any("STT" in s for s in a)
        assert any("Approximation" in s for s in a)
