"""ORB Strategy Lab — Phase 2 backtest v2 regression tests.

Validates new institutional-grade fields in POST /api/backtest response,
including event_filters, session_filter, from_date/to_date, advanced metrics,
trade_log_full with replay, insights, health_score.
"""
import os
import re
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
assert BASE_URL, "REACT_APP_BACKEND_URL must be set"
API = f"{BASE_URL}/api"


@pytest.fixture(scope="session")
def s():
    sess = requests.Session()
    sess.headers.update({"Content-Type": "application/json"})
    return sess


def _run_bt(s, **kwargs):
    payload = {
        "instrument": "NIFTY 50",
        "period_days": 180,
        "seed": 7,
    }
    payload.update(kwargs)
    r = s.post(f"{API}/backtest", json=payload, timeout=60)
    assert r.status_code == 200, f"status={r.status_code} body={r.text[:300]}"
    j = r.json()
    assert j["success"] is True, j
    return j["data"]


# ---------- v2 top-level fields ----------
class TestBacktestV2Fields:
    """Verify POST /api/backtest returns full Phase 2 institutional payload."""

    @pytest.fixture(scope="class")
    def bt(self, s):
        return _run_bt(s)

    def test_advanced_scalar_metrics(self, bt):
        for k in [
            "sharpe_ratio", "sortino_ratio", "calmar_ratio", "recovery_factor",
            "max_dd_duration_days", "avg_dd_duration_days", "exposure_pct",
            "avg_mae_pct", "avg_mfe_pct", "cagr_pct",
        ]:
            assert k in bt, f"missing top-level scalar metric: {k}"
            assert bt[k] is None or isinstance(bt[k], (int, float)), f"{k} type={type(bt[k])}"

    def test_advanced_series_fields(self, bt):
        for k in [
            "drawdown_series", "drawdown_waterfall", "rolling_sharpe",
            "rolling_volatility", "benchmark_curve", "regime_ribbon",
            "monthly_heatmap", "weekday_hour_heatmap",
        ]:
            assert k in bt, f"missing series field: {k}"

    def test_insights_structure(self, bt):
        assert "insights" in bt
        assert isinstance(bt["insights"], list)
        for ins in bt["insights"]:
            for k in ["id", "severity", "category", "claim", "evidence",
                      "action", "action_key", "confidence"]:
                assert k in ins, f"insight missing field {k}: {ins}"
            assert 0 <= ins["confidence"] <= 100

    def test_health_score(self, bt):
        hs = bt.get("health_score")
        assert isinstance(hs, dict)
        assert "score" in hs and isinstance(hs["score"], int)
        assert 0 <= hs["score"] <= 100
        assert hs.get("grade") in ["A+", "A", "B", "C", "D"]
        sub = hs.get("subscores")
        assert isinstance(sub, dict) and len(sub) == 5
        for k, v in sub.items():
            assert 0 <= v <= 100, f"subscore {k}={v} out of [0,100]"
        for listk in ["strengths", "weaknesses", "recommendations"]:
            assert listk in hs
            assert isinstance(hs[listk], list)

    def test_trade_log_full_present(self, bt):
        assert "trade_log_full" in bt
        assert isinstance(bt["trade_log_full"], list)

    def test_trade_log_full_fields(self, bt):
        tlf = bt["trade_log_full"]
        if not tlf:
            pytest.skip("trade_log_full empty (no trades in synthetic data)")
        required = [
            "idx", "date", "day_idx", "type", "entry_ts", "exit_ts",
            "entry_time_str", "exit_time_str", "entry_price", "exit_price",
            "underlying_at_entry", "underlying_at_exit", "strike", "quantity",
            "lots", "pnl", "pnl_pct", "hold_minutes", "outcome", "exit_reason",
            "regime", "weekday", "vix_at_entry", "volume_ratio_at_entry",
            "adx_at_entry", "gap_pct", "is_expiry_week", "mae", "mfe",
            "mae_pct", "mfe_pct", "replay", "filter_checks", "sl_line", "tp_line",
        ]
        t0 = tlf[0]
        missing = [k for k in required if k not in t0]
        assert not missing, f"trade_log_full[0] missing: {missing}"
        # Replay candle structure
        replay = t0["replay"]
        assert isinstance(replay, list) and len(replay) > 0
        c0 = replay[0]
        for k in ["ts", "open", "high", "low", "close", "volume", "ema20", "vwap"]:
            assert k in c0, f"replay candle missing {k}"
        assert isinstance(t0["filter_checks"], list)


# ---------- v2 filters ----------
class TestBacktestV2Filters:
    """Verify event_filters / session_filter / from_date/to_date are applied & echoed."""

    def test_high_vix_filter_drops_days(self, s):
        base = _run_bt(s)
        filtered = _run_bt(s, event_filters=["high_vix"])
        # applied echoes the filter back
        assert filtered.get("applied", {}).get("event_filters") == ["high_vix"]
        # days_eligible should drop (or at most equal, in pathological cases)
        if "days_eligible" in base and "days_eligible" in filtered:
            assert filtered["days_eligible"] <= base["days_eligible"], \
                f"days_eligible did not drop: base={base['days_eligible']} filtered={filtered['days_eligible']}"

    def test_session_power_hour_accepted(self, s):
        bt = _run_bt(s, session_filter="power_hour")
        applied = bt.get("applied", {})
        assert applied.get("session_filter") == "power_hour"

    def test_from_to_date_accepted(self, s):
        bt = _run_bt(s, from_date="2024-06-01", to_date="2024-09-30")
        applied = bt.get("applied", {})
        # Should be echoed back
        assert applied.get("from_date") == "2024-06-01"
        assert applied.get("to_date") == "2024-09-30"

    def test_multiple_event_filters(self, s):
        bt = _run_bt(s, event_filters=["trending", "bullish"])
        assert sorted(bt.get("applied", {}).get("event_filters", [])) == ["bullish", "trending"]

    def test_invalid_event_filter_does_not_crash(self, s):
        # Unknown filter key should be ignored or accepted; must not 500
        r = s.post(f"{API}/backtest", json={
            "instrument": "NIFTY 50",
            "period_days": 90,
            "event_filters": ["does_not_exist"],
        }, timeout=60)
        assert r.status_code in (200, 400, 422), r.status_code


# ---------- regression: sensex still works with v2 layout ----------
class TestBacktestV2Sensex:
    def test_sensex_v2(self, s):
        bt = _run_bt(s, instrument="SENSEX", period_days=120)
        assert "sharpe_ratio" in bt
        assert "health_score" in bt
        assert isinstance(bt["trade_log_full"], list)
