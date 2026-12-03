"""APScheduler-driven 15-min ORB strategy tick (paper mode only).

Changes in this revision:
  - Entry window is actually enforced: the live engine used to take entries at
    any tick while the backtest restricted entries to entry_start-entry_end.
    Live now matches backtest.
  - State (kill switch, daily P&L, trade counter, blocked directions, open
    position) is persisted to disk on every change and reloaded on startup,
    so a server restart no longer silently resets the daily-loss kill switch.
  - Premiums come from a real Kite LTP quote when connected; the modelled
    formula is a labelled fallback only. Costs (slippage + charges) are
    deducted from paper P&L.

PAPER-ONLY BY DESIGN: this module never calls broker order placement.
"""
from __future__ import annotations
import json
import logging
import os
from datetime import datetime, time
from pathlib import Path
from typing import Optional
import pytz
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from database import get_config, insert_trade
from instruments import get_instrument, next_expiry_for, option_symbol, format_expiry
from strategy import compute_current_signal, position_size, _in_entry_window
from costs import apply_slippage, round_trip_charges, DEFAULT_SLIPPAGE_PCT, DEFAULT_BROKERAGE_PER_ORDER
from option_prices import get_live_option_premium, modelled_premium

logger = logging.getLogger(__name__)
IST = pytz.timezone("Asia/Kolkata")

_DEFAULT_STATE_PATH = Path(__file__).parent / "state" / "runner_state.json"


class StrategyRunner:
    def __init__(self, state_path: Optional[Path] = None):
        self.scheduler = AsyncIOScheduler(timezone=IST)
        self.running = False
        self.open_position: Optional[dict] = None
        self.trades_today: int = 0
        self.daily_pnl: float = 0.0
        self.kill_switch: bool = False
        self.sl_blocked_directions: set[str] = set()
        self.last_tick_at: Optional[str] = None
        self.last_signal: Optional[dict] = None
        self.state_path = Path(
            state_path or os.environ.get("RUNNER_STATE_PATH", _DEFAULT_STATE_PATH)
        )
        self._load_state()

    # ---------- state persistence ----------

    def _state_doc(self) -> dict:
        return {
            "date": datetime.now(IST).date().isoformat(),
            "trades_today": self.trades_today,
            "daily_pnl": self.daily_pnl,
            "kill_switch": self.kill_switch,
            "sl_blocked_directions": sorted(self.sl_blocked_directions),
            "open_position": self.open_position,
            "updated_at": datetime.now(IST).isoformat(),
        }

    def _persist_state(self):
        """Atomic write; never let a persistence failure break the tick."""
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._state_doc(), indent=2))
            os.replace(tmp, self.state_path)
        except Exception as e:
            logger.error("[STATE] persist failed: %s", e)

    def _load_state(self):
        """Restore today's state after a restart. A state file from a previous
        day is ignored (a fresh trading day starts clean)."""
        try:
            if not self.state_path.exists():
                return
            doc = json.loads(self.state_path.read_text())
            if doc.get("date") != datetime.now(IST).date().isoformat():
                logger.info("[STATE] state file from %s ignored (new day)", doc.get("date"))
                return
            self.trades_today = int(doc.get("trades_today", 0))
            self.daily_pnl = float(doc.get("daily_pnl", 0.0))
            self.kill_switch = bool(doc.get("kill_switch", False))
            self.sl_blocked_directions = set(doc.get("sl_blocked_directions", []))
            self.open_position = doc.get("open_position")
            logger.info(
                "[STATE] restored: trades=%d pnl=%.2f kill_switch=%s open_position=%s",
                self.trades_today, self.daily_pnl, self.kill_switch,
                bool(self.open_position),
            )
        except Exception as e:
            logger.error("[STATE] load failed (starting clean): %s", e)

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

    # ---------- helpers ----------

    def _resolve_premium(self, inst, strike: int, opt_type: str, expiry, spot: float, vix: float):
        """(premium, source): real Kite LTP when connected, labelled modelled
        fallback otherwise."""
        live = get_live_option_premium(inst, strike, opt_type, expiry)
        if live is not None:
            return live
        return modelled_premium(spot, strike, opt_type, vix)

    # ---------- ticks ----------
    async def tick(self, now: Optional[datetime] = None):
        now = now or datetime.now(IST)
        self.last_tick_at = now.isoformat()
        cfg = await get_config()
        instrument = cfg.get("active_instrument", "NIFTY 50")
        inst = get_instrument(instrument)

        if self.kill_switch:
            return

        # opening-range settings: default ON for the live engine to match the
        # backtest's honest default; older configs without the key get it here.
        cfg.setdefault("use_opening_range", True)
        cfg.setdefault("opening_range_minutes", 15)

        signal_payload = compute_current_signal(inst, cfg)
        self.last_signal = signal_payload
        signal = signal_payload["signal"]

        # close logic runs all session - exits are never gated by the entry window
        if self.open_position:
            await self._check_exit(inst, cfg, signal_payload, now=now)
            return

        if self.trades_today >= cfg.get("max_trades_per_day", 2):
            return
        if signal is None:
            return
        # entry window gate (was missing: live used to enter at any tick)
        if not _in_entry_window(now, cfg.get("entry_start", "09:30"), cfg.get("entry_end", "11:30")):
            logger.info("Signal %s ignored - outside entry window %s-%s",
                        signal, cfg.get("entry_start"), cfg.get("entry_end"))
            return
        if signal in self.sl_blocked_directions:
            return

        await self._enter(inst, cfg, signal, signal_payload)

    async def _enter(self, inst, cfg, signal, signal_payload):
        spot = signal_payload["spot"]
        strike = signal_payload["atm_strike"]
        expiry = next_expiry_for(inst)
        vix = signal_payload["indicators"]["vix"]
        raw_premium, premium_source = self._resolve_premium(inst, strike, signal, expiry, spot, vix)
        slippage_pct = cfg.get("slippage_pct", DEFAULT_SLIPPAGE_PCT)
        entry_premium = apply_slippage(raw_premium, "BUY", slippage_pct)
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
            "premium_source": premium_source,
            "quantity": qty,
            "lots": lots,
            "entry_time": now_ist.isoformat(),
            "vix_at_entry": vix,
            "signal_reasons": signal_payload["reasons"],
        }
        self.trades_today += 1
        self._persist_state()
        logger.info("PAPER ENTRY: %s %s qty=%s @ %.2f (premium %s)",
                    inst.name, symbol, qty, entry_premium, premium_source)

    async def _check_exit(self, inst, cfg, signal_payload, now: Optional[datetime] = None):
        op = self.open_position
        if not op:
            return
        now = now or datetime.now(IST)
        sl_pct = cfg.get("sl_pct", 12.0)
        tp_pct = cfg.get("tp_pct", 20.0)
        hard_exit = cfg.get("hard_exit_time", "15:00")
        slippage_pct = cfg.get("slippage_pct", DEFAULT_SLIPPAGE_PCT)
        spot = signal_payload["spot"]
        vix = signal_payload["indicators"]["vix"]

        # expiry stored as "23JAN25"; reconstruct a date for the symbol lookup
        try:
            expiry_date = datetime.strptime(op["expiry"], "%d%b%y").date()
        except Exception:
            expiry_date = next_expiry_for(inst)
        raw_premium, exit_source = self._resolve_premium(
            inst, op["strike"], op["option_type"], expiry_date, spot, vix
        )
        cur_premium = apply_slippage(raw_premium, "SELL", slippage_pct)
        pnl_pct = (cur_premium - op["entry_price"]) / op["entry_price"] * 100.0
        exit_reason = None
        if pnl_pct <= -sl_pct:
            exit_reason = "SL"
        elif pnl_pct >= tp_pct:
            exit_reason = "TP"
        else:
            heh, hem = [int(x) for x in hard_exit.split(":")]
            if now.time() >= time(heh, hem):
                exit_reason = "HardExit"

        if exit_reason is None:
            return

        gross_pnl = (cur_premium - op["entry_price"]) * op["quantity"]
        charges = round_trip_charges(
            buy_price=op["entry_price"], sell_price=cur_premium, qty=op["quantity"],
            exchange=inst.options_exchange,
            brokerage_per_order=cfg.get("brokerage_per_order", DEFAULT_BROKERAGE_PER_ORDER),
        )
        pnl_inr = gross_pnl - charges["total"]
        now_iso = now.isoformat()
        sources = {op.get("premium_source", "MODELLED"), exit_source}
        premium_source = sources.pop() if len(sources) == 1 else "MIXED"
        trade_doc = {
            "date": now.date().isoformat(),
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
            "gross_pnl": round(gross_pnl, 2),
            "charges": charges,
            "pnl": round(pnl_inr, 2),
            "premium_source": premium_source,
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
        self._persist_state()
        logger.info("PAPER EXIT: %s %s reason=%s gross=%.2f charges=%.2f net=%.2f",
                    op["instrument"], op["symbol"], exit_reason, gross_pnl,
                    charges["total"], pnl_inr)

    async def daily_reset(self):
        self.open_position = None
        self.trades_today = 0
        self.daily_pnl = 0.0
        self.kill_switch = False
        self.sl_blocked_directions = set()
        self._persist_state()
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
