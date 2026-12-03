"""Tests for the live engine guards: entry window enforcement and
kill-switch / daily-state persistence across restarts.

Run from backend/ with: pytest tests/test_scheduler_guards.py -v
MongoDB is NOT required: get_config / insert_trade are patched out.
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch, AsyncMock

import pytest
import pytz

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scheduler import StrategyRunner  # noqa: E402

IST = pytz.timezone("Asia/Kolkata")

_CFG = {
    "active_instrument": "NIFTY 50",
    "capital": 100000.0,
    "risk_per_trade_pct": 1.5,
    "sl_pct": 12.0,
    "tp_pct": 20.0,
    "max_trades_per_day": 2,
    "daily_loss_limit_pct": 10.0,
    "entry_start": "09:30",
    "entry_end": "11:30",
    "hard_exit_time": "15:00",
}

_SIGNAL = {
    "instrument": "NIFTY 50",
    "signal": "CE",
    "reasons": [{"name": "Opening range breakout", "pass": True, "detail": "x"}],
    "indicators": {"vwap": 1, "ema20": 1, "adx": 30, "vix": 14.0, "volume_ratio": 2.0},
    "atm_strike": 24100,
    "expiry": "08DEC26",
    "spot": 24105.0,
    "symbol": "NIFTY08DEC2624100CE",
    "source": "SYNTHETIC",
}


def _runner(tmp_path):
    return StrategyRunner(state_path=tmp_path / "runner_state.json")


@pytest.mark.asyncio
async def test_entry_blocked_outside_window(tmp_path):
    r = _runner(tmp_path)
    with patch("scheduler.get_config", new=AsyncMock(return_value=dict(_CFG))), \
         patch("scheduler.compute_current_signal", return_value=dict(_SIGNAL)):
        # 14:00 - signal present, but entry window is 09:30-11:30
        await r.tick(now=IST.localize(datetime(2026, 12, 3, 14, 0)))
    assert r.open_position is None
    assert r.trades_today == 0


@pytest.mark.asyncio
async def test_entry_allowed_inside_window(tmp_path):
    r = _runner(tmp_path)
    with patch("scheduler.get_config", new=AsyncMock(return_value=dict(_CFG))), \
         patch("scheduler.compute_current_signal", return_value=dict(_SIGNAL)):
        await r.tick(now=IST.localize(datetime(2026, 12, 3, 10, 0)))
    assert r.open_position is not None
    assert r.open_position["option_type"] == "CE"
    assert r.trades_today == 1


@pytest.mark.asyncio
async def test_exit_still_runs_outside_window(tmp_path):
    """An open position must keep being managed after 11:30 - only entries gate."""
    r = _runner(tmp_path)
    with patch("scheduler.get_config", new=AsyncMock(return_value=dict(_CFG))), \
         patch("scheduler.compute_current_signal", return_value=dict(_SIGNAL)):
        await r.tick(now=IST.localize(datetime(2026, 12, 3, 10, 0)))
        assert r.open_position is not None
        # 15:05 -> past the 15:00 hard exit; the position must close even
        # though entries stopped at 11:30
        with patch("scheduler.insert_trade", new=AsyncMock()) as ins:
            await r.tick(now=IST.localize(datetime(2026, 12, 3, 15, 5)))
    assert r.open_position is None
    assert ins.called, "HardExit must be recorded even outside the entry window"
    closed = ins.call_args[0][0]
    assert closed["exit_reason"] == "HardExit"
    assert closed["charges"]["total"] > 0  # costs deducted on paper trades too


@pytest.mark.asyncio
async def test_kill_switch_blocks_entries(tmp_path):
    r = _runner(tmp_path)
    r.kill_switch = True
    with patch("scheduler.get_config", new=AsyncMock(return_value=dict(_CFG))), \
         patch("scheduler.compute_current_signal", return_value=dict(_SIGNAL)):
        await r.tick(now=IST.localize(datetime(2026, 12, 3, 10, 0)))
    assert r.open_position is None


class TestStatePersistence:
    def test_kill_switch_survives_restart(self, tmp_path):
        r1 = _runner(tmp_path)
        r1.kill_switch = True
        r1.daily_pnl = -10500.0
        r1.trades_today = 2
        r1.sl_blocked_directions = {"CE"}
        r1._persist_state()

        r2 = _runner(tmp_path)  # simulates a server restart
        assert r2.kill_switch is True
        assert r2.daily_pnl == -10500.0
        assert r2.trades_today == 2
        assert r2.sl_blocked_directions == {"CE"}

    def test_open_position_survives_restart(self, tmp_path):
        r1 = _runner(tmp_path)
        r1.open_position = {"symbol": "NIFTY08DEC2624100CE", "entry_price": 101.5}
        r1._persist_state()
        r2 = _runner(tmp_path)
        assert r2.open_position["symbol"] == "NIFTY08DEC2624100CE"

    def test_stale_state_from_previous_day_ignored(self, tmp_path):
        path = tmp_path / "runner_state.json"
        path.write_text(json.dumps({
            "date": "2020-01-01",  # some old day
            "kill_switch": True, "daily_pnl": -99999.0, "trades_today": 9,
            "sl_blocked_directions": ["CE", "PE"], "open_position": {"symbol": "OLD"},
        }))
        r = _runner(tmp_path)
        assert r.kill_switch is False
        assert r.daily_pnl == 0.0
        assert r.open_position is None

    def test_corrupt_state_file_starts_clean(self, tmp_path):
        (tmp_path / "runner_state.json").write_text("{not json")
        r = _runner(tmp_path)
        assert r.kill_switch is False
