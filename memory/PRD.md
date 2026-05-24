# ORB Strategy Lab — PRD

## Original problem statement
Build a full-stack intraday options trading automation platform called "ORB Strategy Lab" for Indian markets. Supports NIFTY 50 (NSE/NFO, lot 65, strike step 50, Tuesday expiry) and SENSEX (BSE/BFO, lot 20, strike step 100, Thursday expiry) weekly ATM options. React + Tailwind frontend, Python FastAPI backend, Zerodha Kite Connect broker, synthetic data fallback. Four sections: Strategy Configuration, Live Trading Dashboard, Backtesting Engine, Trade Journal.

## Architecture (as built)
- Backend: FastAPI + APScheduler + Motor (MongoDB) — port 8001
- Database: MongoDB (adapted from SQLite per Emergent platform mandate; data models preserved 1:1)
- Frontend: React + Tailwind + shadcn/ui + Recharts (CRA) — port 3000
- Broker: kiteconnect 5.2.0 with graceful no-credential paper-mode fallback
- Indicators: EMA20, intraday VWAP, ADX(14) — implemented in pandas/numpy directly
- Synthetic data generator (per-instrument calibration) for backtesting + offline signal
- Theme: dark + light toggle, IBM Plex Sans headings, Inter body, JetBrains Mono numbers

## Core requirements (static)
- 6-filter ORB entry: ORB breakout/breakdown · VWAP · EMA20 · Volume>1.5x · ADX>20 · VIX>13
- Exits: SL 12% / TP 20% / Hard exit 15:00 IST / No re-entry after SL same direction
- Risk: 1.5% per trade, max 2 trades/day, daily kill switch at -10%
- Position sizing: floor(risk_amt / (entry × sl_pct × lot_size)) lots
- Entry window 09:30–11:30 IST only; APScheduler 15-min ticks
- Instrument constants are HARDCODED (never user-editable)

## What's been implemented (2026-02)
- Phase 1 MVP complete:
  - Backend modules: instruments.py, database.py, indicators.py, synthetic.py, broker.py, strategy.py, backtest.py, scheduler.py, server.py
  - All required REST endpoints: /api/health, /api/status, /api/config (GET/POST), /api/login (GET/POST), /api/start, /api/stop, /api/signal, /api/trades (+ /today), /api/stats/daily, /api/backtest, /api/instruments
  - Backtest engine returns all 13 required metric fields + equity curve + monthly P&L + regime breakdown + trade log
  - APScheduler runner with daily reset + EOD cleanup
  - 4 frontend pages: Dashboard, Backtest, Config, Journal
  - Components: Sidebar, StatusBar, MetricCard, SignalBadge, TradeTable, EquityChart, Disclaimer
  - Theme toggle, paper banner, kill-switch banner, instrument-switch confirm dialog
  - CSV export from journal, P&L by weekday + entry-hour scatter charts
  - All interactive elements include data-testid attributes

## Deferred / future (P1/P2)
- P1: Real historical-data backtest path when Kite is connected (currently always synthetic)
- P1: Persist Kite tokens in DB instead of .env (env-only today)
- P2: Multi-leg / hedged strategies
- P2: Telegram alerts on signal / kill switch
- P2: Per-session log streaming over websockets

## Next action items
- Run testing_agent_v3 backend coverage
- Smoke test instrument switch + start/stop flow
- Iterate on user feedback for live Kite token flow
