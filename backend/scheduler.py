"""APScheduler-driven 15-min ORB strategy tick (paper mode only by default)."""
from __future__ import annotations
import asyncio
import logging
from datetime import datetime, time
from typing import Optional
import pytz
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from database import get_db, get_config, insert_trade
from instruments import get_instrument, atm_strike, next_expiry_for, option_symbol, format_expiry
from strategy import compute_current_signal, position_size
from synthetic import option_premium_from_underlying
import pandas as pd

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class StrategyRunner:
    def __init__(self):
        self.scheduler = AsyncIOScheduler(timezone=IST)
        self.running = False
        self.open_position: Optional[dict] = None
        self.trades_today: int = 0
        self.daily_pnl: float = 0.0
        self.kill_switch: bool = False
        self.sl_blocked_directions: set[str] = set()
        self.last_tick_at: Optional[str] = None
        self.last_signal: Optional[dict] = None

    # ---------- lifecycle ----------
    def start(self):
        if self.running:
            return
        # every 15 minutes between 09:30 and 15:00 IST, Mon-Fri
        self.scheduler.add_job(
            self.tick, CronTrigger(day_of_week="mon-fri", hour="9-14", minute="0,15,30,45"),
            id="orb-tick", replace_existing=True, max_instances=1,
        )
        self.scheduler.add_job(
            self.daily_reset, CronTrigger(day_of_week="mon-fri", hour=9, minute=10),
            id="orb-reset", replace_existing=True,
        )
        self.scheduler.add_job(
            self.eod_cleanup, CronTrigger(day_of_week="mon-fri", hour=15, minute=15),
            id="orb-eod", replace_existing=True,
        )
        if not self.scheduler.running:
            self.scheduler.start()
        self.running = True
        logger.info("Strategy runner started")

    def stop(self):
        if self.scheduler.running:
            try:
                self.scheduler.remove_all_jobs()
            except Exception:
                pass
        self.running = False
        logger.info("Strategy runner stopped")

    def status(self) -> dict:
        return {
            "running": self.running,
            "trades_today": self.trades_today,
            "daily_pnl": round(self.daily_pnl, 2),
            "kill_switch": self.kill_switch,
            "open_position": self.open_position,
            "last_tick_at": self.last_tick_at,
        }

    # ---------- ticks ----------
    async def tick(self):
        self.last_tick_at = datetime.now(IST).isoformat()
        cfg = await get_config()
        instrument = cfg.get("active_instrument", "NIFTY 50")
        inst = get_instrument(instrument)

        if self.kill_switch:
            return

        signal_payload = compute_current_signal(inst, cfg)
        self.last_signal = signal_payload
        signal = signal_payload["signal"]

        # close logic
        if self.open_position:
            await self._check_exit(inst, cfg, signal_payload)
            return

        if self.trades_today >= cfg.get("max_trades_per_day", 2):
            return
        if signal is None:
            return
        if signal in self.sl_blocked_directions:
            return

        await self._enter(inst, cfg, signal, signal_payload)

    async def _enter(self, inst, cfg, signal, signal_payload):
        spot = signal_payload["spot"]
        strike = signal_payload["atm_strike"]
        expiry = next_expiry_for(inst)
        entry_premium = float(option_premium_from_underlying(
            pd.Series([spot]), strike, signal, signal_payload["indicators"]["vix"]
        ).iloc[0])
        lots = position_size(
            capital=cfg.get("capital", 100000.0),
            risk_pct=cfg.get("risk_per_trade_pct", 1.5),
            entry_price=entry_premium,
            sl_pct=cfg.get("sl_pct", 12.0),
            lot_size=inst.lot_size,
        )
        qty = lots * inst.lot_size
        symbol = option_symbol(inst, strike, signal, expiry)
        now_ist = datetime.now(IST)
        self.open_position = {
            "instrument": inst.name,
            "symbol": symbol,
            "option_type": signal,
            "strike": strike,
            "expiry": format_expiry(expiry),
            "entry_price": round(entry_premium, 2),
            "quantity": qty,
            "lots": lots,
            "entry_time": now_ist.isoformat(),
            "vix_at_entry": signal_payload["indicators"]["vix"],
            "signal_reasons": signal_payload["reasons"],
        }
        self.trades_today += 1
        logger.info("PAPER ENTRY: %s %s qty=%s @ %.2f", inst.name, symbol, qty, entry_premium)

    async def _check_exit(self, inst, cfg, signal_payload):
        op = self.open_position
        if not op:
            return
        sl_pct = cfg.get("sl_pct", 12.0)
        tp_pct = cfg.get("tp_pct", 20.0)
        hard_exit = cfg.get("hard_exit_time", "15:00")
        spot = signal_payload["spot"]
        cur_premium = float(option_premium_from_underlying(
            pd.Series([spot]), op["strike"], op["option_type"], signal_payload["indicators"]["vix"]
        ).iloc[0])
        pnl_pct = (cur_premium - op["entry_price"]) / op["entry_price"] * 100.0
        exit_reason = None
        if pnl_pct <= -sl_pct:
            exit_reason = "SL"
        elif pnl_pct >= tp_pct:
            exit_reason = "TP"
        else:
            now_ist = datetime.now(IST).time()
            heh, hem = [int(x) for x in hard_exit.split(":")]
            if now_ist >= time(heh, hem):
                exit_reason = "HardExit"

        if exit_reason is None:
            return

        pnl_inr = (cur_premium - op["entry_price"]) * op["quantity"]
        now_iso = datetime.now(IST).isoformat()
        trade_doc = {
            "date": datetime.now(IST).date().isoformat(),
            "entry_time": op["entry_time"],
            "exit_time": now_iso,
            "instrument": op["instrument"],
            "symbol": op["symbol"],
            "option_type": op["option_type"],
            "strike": op["strike"],
            "expiry": op["expiry"],
            "entry_price": op["entry_price"],
            "exit_price": round(cur_premium, 2),
            "quantity": op["quantity"],
            "pnl": round(pnl_inr, 2),
            "exit_reason": exit_reason,
            "paper_trade": True,
            "signal_reasons": op.get("signal_reasons", []),
        }
        await insert_trade(trade_doc)
        self.daily_pnl += pnl_inr
        if exit_reason == "SL":
            self.sl_blocked_directions.add(op["option_type"])
        # kill switch
        capital = cfg.get("capital", 100000.0)
        limit = capital * (cfg.get("daily_loss_limit_pct", 10.0) / 100.0)
        if self.daily_pnl <= -limit:
            self.kill_switch = True
            logger.warning("Daily kill switch triggered: pnl=%.2f", self.daily_pnl)
        self.open_position = None
        logger.info("PAPER EXIT: %s %s reason=%s pnl=%.2f", op["instrument"], op["symbol"], exit_reason, pnl_inr)

    async def daily_reset(self):
        self.open_position = None
        self.trades_today = 0
        self.daily_pnl = 0.0
        self.kill_switch = False
        self.sl_blocked_directions = set()
        logger.info("Daily reset done at %s", datetime.now(IST).isoformat())

    async def eod_cleanup(self):
        # force-close any open position
        cfg = await get_config()
        inst = get_instrument(cfg.get("active_instrument", "NIFTY 50"))
        if self.open_position:
            self.last_signal = compute_current_signal(inst, cfg)
            await self._check_exit(inst, cfg, self.last_signal)

    # ---------- manual ----------
    async def force_reset_on_instrument_switch(self):
        await self.daily_reset()


runner = StrategyRunner()


def get_runner() -> StrategyRunner:
    return runner
