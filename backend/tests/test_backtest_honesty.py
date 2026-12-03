"""Tests for the honesty layer in the backtest: costs, premium provenance,
opening-range default, and warnings. No DB or Kite credentials required -
these run on the synthetic generator.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import backtest as bt  # noqa: E402


def _run(**over):
    params = {"instrument": "NIFTY 50", "period_days": 40, "seed": 7}
    params.update(over)
    return bt.run_backtest(params)


class TestCostsInBacktest:
    def test_costs_block_present_with_breakdown(self):
        out = _run()
        costs = out["costs"]
        assert costs["include_costs"] is True
        assert "total_charges" in costs and "assumptions" in costs
        assert costs["net_pnl"] == pytest.approx(out["final_equity"] - out["capital"], abs=0.02)

    def test_net_equals_gross_minus_charges_per_trade(self):
        out = _run()
        for t in out["trade_log_full"]:
            if t["charges"] is None:
                continue
            assert t["pnl"] == pytest.approx(t["gross_pnl"] - t["charges"]["total"], abs=0.05)

    def test_charges_reduce_net_vs_gross(self):
        out = _run()
        if out["costs"]["total_charges"] > 0:
            assert out["costs"]["net_pnl"] < out["costs"]["gross_pnl"]

    def test_include_costs_false_disables_charges(self):
        out = _run(include_costs=False)
        assert out["costs"]["include_costs"] is False
        assert out["costs"]["total_charges"] == 0
        for t in out["trade_log_full"]:
            assert t["charges"] is None
            assert t["pnl"] == pytest.approx(t["gross_pnl"], abs=0.01)

    def test_slippage_widens_entry_over_exit_math(self):
        """With slippage on, entry fill must be above raw premium; the trade
        log stores post-slippage fills, so pnl_pct must be consistent with
        entry/exit prices."""
        out = _run(slippage_pct=1.0)
        for t in out["trade_log_full"]:
            expected = (t["exit_price"] - t["entry_price"]) / t["entry_price"] * 100.0
            assert t["pnl_pct"] == pytest.approx(expected, abs=0.05)


class TestPremiumProvenance:
    def test_every_trade_tagged(self):
        out = _run()
        for t in out["trade_log_full"]:
            assert t["option_price_source"] in ("MODELLED", "KITE_HISTORICAL", "MIXED")

    def test_synthetic_path_warns_about_modelled_premiums(self):
        out = _run()  # no broker -> MODELLED
        joined = " ".join(out["warnings"]).lower()
        assert "modelled" in joined

    def test_synthetic_path_warns_about_synthetic_underlying(self):
        out = _run()
        assert out["data_source"] == "SYNTHETIC"
        assert any("SYNTHETIC" in w for w in out["warnings"])

    def test_option_price_source_counts_cover_all_trades(self):
        out = _run()
        total = sum(out["option_price_source"].values())
        assert total == out["total_trades"]


class TestOpeningRangeDefault:
    def test_breakout_reference_defaults_to_opening_range(self):
        out = _run()
        assert out["breakout_reference"] == "opening_range"

    def test_can_disable_opening_range(self):
        out = _run(use_opening_range=False)
        assert out["breakout_reference"] == "prev_candle"

    def test_results_still_well_formed_with_or(self):
        out = _run(use_opening_range=True, opening_range_minutes=15)
        assert out["total_trades"] >= 0
        assert 0 <= out["win_rate"] <= 100
        assert isinstance(out["equity_curve"], list) and out["equity_curve"]
