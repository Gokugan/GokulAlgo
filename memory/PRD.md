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
- 4-level Price Anchor resolution: LIVE (Kite) → CACHE (MongoDB) → CONFIG → DEFAULT
- Theme: dark + light toggle, IBM Plex Sans headings, Inter body, JetBrains Mono numbers

## Core requirements (static)
- 6-filter ORB entry: ORB breakout/breakdown · VWAP · EMA20 · Volume>1.5x · ADX>20 · VIX>13
- Exits: SL 12% / TP 20% / Hard exit 15:00 IST / No re-entry after SL same direction
- Risk: 1.5% per trade, max 2 trades/day, daily kill switch at -10%
- Position sizing: floor(risk_amt / (entry × sl_pct × lot_size)) lots
- Entry window 09:30–11:30 IST only; APScheduler 15-min ticks
- Instrument constants are HARDCODED (never user-editable)

## What's been implemented (2026-02)
### Phase 1 MVP (DONE)
- Backend modules: instruments.py, database.py, indicators.py, synthetic.py, broker.py, strategy.py, backtest.py, scheduler.py, server.py
- REST endpoints: /api/health, /api/status, /api/config, /api/login, /api/start, /api/stop, /api/signal, /api/trades, /api/stats/daily, /api/backtest, /api/instruments
- 4 frontend pages, sidebar, status bar, theme toggle, paper banner, kill-switch banner
- CSV export from journal, P&L by weekday + entry-hour scatter

### Phase 2 — Institutional Backtest Redesign (DONE)
- Full v2 /api/backtest payload: Sharpe, Sortino, Calmar, recovery factor, MAE/MFE, drawdown waterfall, rolling Sharpe/vol, benchmark curve, regime ribbon, monthly heatmap, weekday×hour heatmap
- Trade Replay Modal with custom SVG candlestick chart + filter checks
- AI Insights panel + Strategy Health Score (0-100, A+..D grade)
- Period filter (presets + custom range), event filters, session filters

### Phase 9 — Live Data Pipeline (DONE)
- `market_data.get_market_data()` returns either Kite historical OHLCV or anchored synthetic
- `price_cache.py` MongoDB collection with LIVE / CACHE / CONFIG / DEFAULT provenance
- Backtest engine consumes the same pipeline — backtests use live data when connected
- `SourcePill` UI everywhere shows data provenance

### Phase 10 — Volume-Bearing Futures Pipeline (DONE — 2026-02)
- **Root cause fixed**: Kite Connect index-spot historical (NIFTY 50 token 256265 / SENSEX 265) returns `volume=0` on every bar. VWAP was therefore NaN everywhere → `dropna` killed all rows → `days_total=0 / total_trades=0`.
- **New `futures_resolver.py`**: discovers active FUT contracts via `KiteConnect.instruments(exchange)` with 6-hour in-memory TTL cache; computes front-month windows for any [from_dt, to_dt] range; reports coverage % and rollover gaps.
- **`market_data._live_futures_candles()`**: stitches per-contract 15-min OHLCV across rolling front-month contracts → returns volume-bearing DataFrame tagged `source_detail=LIVE_FUT`.
- **Fallback chain**: futures → index spot (refuses if volume=0) → synthetic. Each layer logs its decision.
- **API payload**: `data_source` (LIVE/SYNTHETIC) + new `data_source_detail` (LIVE_FUT / LIVE_SPOT / SYNTHETIC) + `futures_meta` { contracts, coverage_pct, rollover_gaps, back_adjusted=false }.
- **UI**: Backtest header now shows `FUT · N contracts · X%` badge or `SPOT` badge alongside the data source pill so users can tell whether their backtest is futures-backed.
- **Tests**: 11 new tests (`test_futures_resolver.py` × 7 unit + `test_futures_pipeline.py` × 4 integration) — full 59/59 backend GREEN.

### Code Quality Refactor (DONE — 2026-02)
- `backend/backtest.py` — `run_backtest()` reduced from 542 lines (complexity 101) to ~80 lines. Split into single-responsibility helpers: `_parse_params`, `_load_market_frame`, `_build_day_meta`, `_simulate_day`, `_build_trade`, `_build_replay`, `_compute_core_metrics`, `_compute_heatmaps`, `_compute_regime_breakdown`. Duplicate trade-record construction (entry-exit vs EOD flush) deduplicated.
- `frontend/src/pages/Backtest.jsx` — reduced from 728 lines to ~230 lines. Split into 6 sub-components under `components/backtest/`: `BacktestConfigPanel`, `BacktestOverviewTab`, `BacktestRiskTab`, `BacktestRegimesTab`, `BacktestTradesTab`, `BacktestStabilityTab` + `insightActions.js` helper. `useMemo` applied to monthly/scatter/heatmap computations. `index-as-key` anti-patterns fixed (now uses semantic keys like `r.name`, `b.day`, `m.month`, `t.date-entry_ts-i`).
- Regression-free: 48/48 backend pytest GREEN; full frontend smoke + tab traversal GREEN.

## Deferred / future (P1/P2)
- **P0 Realism settings**: slippage, ₹20 Zerodha brokerage, execution delay, spread, liquidity filters
- **P0 Price Cache TTL**: `MAX_CACHE_AGE_HOURS=24` → downgrade to `STALE_CACHE`
- **P1 Continuous futures back-adjustment**: at each contract rollover, apply a multiplicative back-adjustment factor so the stitched series is gap-free. Currently `back_adjusted=false` and we log the gap %.
- **P1 Persist FUT contracts to Mongo**: today the in-memory cache vanishes on restart and only ~3 currently-active contracts are visible; persisting historical tokens over time will deepen backtest coverage.
- **P1 Kite startup health check**: ping `broker.historical()` to validate hardcoded index tokens
- **P1 Real-time Kite WebSocket ticker** for live spot price stream
- **P1 Persist Kite tokens** in MongoDB instead of .env
- **P2 Multi-strategy portfolio** + grid parameter sweep
- **P2 Telegram alerts** on signal / kill switch
- FastAPI `lifespan` migration (replace deprecated `@app.on_event`)
- Hermetic test env (decouple `test_orb_backtest_v2.py` from REACT_APP_BACKEND_URL)

## Next action items
- Realism settings (slippage / brokerage / spread / delay)
- Price-cache TTL
- Kite instrument-token startup self-test
