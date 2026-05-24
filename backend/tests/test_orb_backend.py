"""ORB Strategy Lab — backend API regression tests.

Covers: health, status, instruments, config (CRUD + invalid), signal,
strategy start/stop, backtest (NIFTY/SENSEX/invalid), trades, daily stats, login.
All responses follow the {success, data, error} envelope.
"""
import os
import datetime as dt
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://intraday-orb.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"


@pytest.fixture(scope="session")
def s():
    sess = requests.Session()
    sess.headers.update({"Content-Type": "application/json"})
    return sess


def _envelope(r):
    assert r.headers.get("content-type", "").startswith("application/json"), r.text[:200]
    j = r.json()
    assert "success" in j and "data" in j and "error" in j, j
    return j


# ---------- health & basic ----------
class TestHealth:
    def test_health(self, s):
        r = s.get(f"{API}/health")
        assert r.status_code == 200
        j = _envelope(r)
        assert j["success"] is True
        assert j["data"]["status"] == "up"
        assert "time" in j["data"]


class TestStatus:
    def test_status_fields(self, s):
        r = s.get(f"{API}/status")
        assert r.status_code == 200
        j = _envelope(r)
        assert j["success"] is True
        d = j["data"]
        for k in ["connected", "paper_mode", "vix", "nifty_spot", "sensex_spot",
                  "active_instrument", "trades_today", "daily_pnl", "kill_switch",
                  "strategy_running", "market_open", "server_time_ist"]:
            assert k in d, f"missing key {k}"
        assert isinstance(d["connected"], bool)
        assert isinstance(d["paper_mode"], bool)
        assert isinstance(d["vix"], (int, float))
        assert d["active_instrument"] in ["NIFTY 50", "SENSEX"]


# ---------- instruments ----------
class TestInstruments:
    def test_instruments_constants(self, s):
        r = s.get(f"{API}/instruments")
        assert r.status_code == 200
        j = _envelope(r)
        d = j["data"]
        assert "NIFTY 50" in d and "SENSEX" in d
        n = d["NIFTY 50"]
        assert n["lot_size"] == 65
        assert n["strike_step"] == 50
        assert n["options_exchange"] == "NFO"
        assert n["expiry_label"].lower() == "tuesday"
        sx = d["SENSEX"]
        assert sx["lot_size"] == 20
        assert sx["strike_step"] == 100
        assert sx["options_exchange"] == "BFO"
        assert sx["expiry_label"].lower() == "thursday"


# ---------- config ----------
class TestConfig:
    def test_get_default_config(self, s):
        r = s.get(f"{API}/config")
        assert r.status_code == 200
        j = _envelope(r)
        cfg = j["data"]
        assert cfg["active_instrument"] == "NIFTY 50"
        assert cfg.get("paper_trade") is True
        # lot/step must NOT be in config (they're hardcoded per instrument)
        assert "lot_size" not in cfg
        assert "strike_step" not in cfg

    def test_switch_to_sensex_and_back(self, s):
        r = s.post(f"{API}/config", json={"active_instrument": "SENSEX"})
        assert r.status_code == 200
        j = _envelope(r)
        assert j["success"] is True
        assert j["data"]["active_instrument"] == "SENSEX"

        # Verify status reflects change
        r2 = s.get(f"{API}/status")
        assert r2.json()["data"]["active_instrument"] == "SENSEX"

        # switch back
        r3 = s.post(f"{API}/config", json={"active_instrument": "NIFTY 50"})
        assert r3.json()["data"]["active_instrument"] == "NIFTY 50"

    def test_invalid_instrument_returns_failure(self, s):
        r = s.post(f"{API}/config", json={"active_instrument": "BANKNIFTY"})
        # endpoint returns 4xx with success:false envelope
        j = r.json()
        assert j["success"] is False
        assert j["error"]


# ---------- signal ----------
class TestSignal:
    def test_signal_structure(self, s):
        # ensure NIFTY active
        s.post(f"{API}/config", json={"active_instrument": "NIFTY 50"})
        r = s.get(f"{API}/signal")
        assert r.status_code == 200
        j = _envelope(r)
        d = j["data"]
        for k in ["instrument", "signal", "reasons", "indicators", "atm_strike", "expiry", "symbol"]:
            assert k in d, f"missing {k}"
        assert d["signal"] in [None, "CE", "PE"]
        assert isinstance(d["reasons"], list)
        assert len(d["reasons"]) == 6, f"expected 6 reasons, got {len(d['reasons'])}: {d['reasons']}"
        ind = d["indicators"]
        for k in ["vwap", "ema20", "adx", "vix", "volume_ratio"]:
            assert k in ind, f"missing indicator {k}"
        # ATM strike must be multiple of 50 for NIFTY
        assert d["atm_strike"] % 50 == 0

    def test_signal_sensex_strike_multiple(self, s):
        s.post(f"{API}/config", json={"active_instrument": "SENSEX"})
        r = s.get(f"{API}/signal")
        j = _envelope(r)
        d = j["data"]
        assert d["instrument"] == "SENSEX"
        assert d["atm_strike"] % 100 == 0
        # restore
        s.post(f"{API}/config", json={"active_instrument": "NIFTY 50"})


# ---------- start/stop ----------
class TestRunner:
    def test_start_then_stop(self, s):
        r = s.post(f"{API}/start")
        assert r.status_code == 200
        assert r.json()["data"]["running"] is True

        st = s.get(f"{API}/status").json()["data"]
        assert st["strategy_running"] is True

        r2 = s.post(f"{API}/stop")
        assert r2.status_code == 200
        assert r2.json()["data"]["running"] is False

        st2 = s.get(f"{API}/status").json()["data"]
        assert st2["strategy_running"] is False


# ---------- backtest ----------
class TestBacktest:
    REQUIRED_KEYS = ["total_trades", "win_count", "loss_count", "win_rate",
                     "profit_factor", "max_drawdown_pct", "net_return_pct",
                     "avg_hold_minutes", "max_consecutive_losses",
                     "expectancy_per_trade", "rr_ratio", "equity_curve",
                     "monthly_pnl", "trade_log", "regime_breakdown"]

    def test_backtest_nifty(self, s):
        r = s.post(f"{API}/backtest", json={"instrument": "NIFTY 50", "period_days": 90})
        assert r.status_code == 200, r.text[:300]
        j = _envelope(r)
        assert j["success"] is True
        d = j["data"]
        for k in self.REQUIRED_KEYS:
            assert k in d, f"missing backtest key {k}"
        assert isinstance(d["equity_curve"], list)
        assert isinstance(d["monthly_pnl"], list)
        assert isinstance(d["trade_log"], list)
        assert isinstance(d["regime_breakdown"], dict)
        assert d["total_trades"] >= 0
        assert d["win_count"] + d["loss_count"] <= d["total_trades"] or d["total_trades"] == 0

    def test_backtest_sensex(self, s):
        r = s.post(f"{API}/backtest", json={"instrument": "SENSEX", "period_days": 90})
        assert r.status_code == 200, r.text[:300]
        d = r.json()["data"]
        # confirm lot_size and strike_step echoed (or checked inline in trades)
        # backtest response may not include lot directly — check trade_log entry if present
        # otherwise verify regime_breakdown exists
        assert "regime_breakdown" in d
        # if any trade exists, lot_size should appear
        if d["trade_log"]:
            t0 = d["trade_log"][0]
            # at least quantity/lot reference
            if "lot_size" in t0:
                assert t0["lot_size"] == 20
            if "strike_step" in t0:
                assert t0["strike_step"] == 100
        # also accept lot_size at top level
        if "lot_size" in d:
            assert d["lot_size"] == 20
        if "strike_step" in d:
            assert d["strike_step"] == 100

    def test_backtest_invalid_instrument(self, s):
        r = s.post(f"{API}/backtest", json={"instrument": "FOO", "period_days": 30})
        j = r.json()
        assert j["success"] is False
        assert j["error"]


# ---------- trades ----------
class TestTrades:
    def test_trades_list(self, s):
        r = s.get(f"{API}/trades")
        assert r.status_code == 200
        j = _envelope(r)
        assert isinstance(j["data"], list)

    def test_trades_today(self, s):
        r = s.get(f"{API}/trades/today")
        assert r.status_code == 200
        j = _envelope(r)
        assert isinstance(j["data"], list)
        today = dt.datetime.now().date().isoformat()
        for t in j["data"]:
            assert t.get("date") == today

    def test_trades_filter_sensex(self, s):
        r = s.get(f"{API}/trades", params={"instrument": "SENSEX"})
        assert r.status_code == 200
        j = _envelope(r)
        assert isinstance(j["data"], list)
        for t in j["data"]:
            assert t["instrument"] == "SENSEX"


class TestStats:
    def test_daily_stats(self, s):
        r = s.get(f"{API}/stats/daily")
        assert r.status_code == 200
        j = _envelope(r)
        assert isinstance(j["data"], list)


# ---------- login ----------
class TestLogin:
    def test_login_url_without_api_key(self, s):
        # ensure no creds set
        r = s.get(f"{API}/login")
        # Either 200 with success:false OR 4xx envelope
        j = r.json()
        # If broker has no key, should fail
        if not j["success"]:
            assert j["error"]

    def test_login_post_bogus_token(self, s):
        r = s.post(f"{API}/login", json={
            "request_token": "FAKE_TOKEN_XYZ",
            "api_key": "bogus_key_test",
            "api_secret": "bogus_secret_test",
        })
        # Must NOT be a 500
        assert r.status_code != 500, f"unexpected 500: {r.text[:300]}"
        j = r.json()
        assert j["success"] is False
        assert j["error"]
        # cleanup: clear creds
        s.post(f"{API}/config", json={"kite_api_key": "", "kite_api_secret": ""})
