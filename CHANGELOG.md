# Changelog — honesty pass (Dec 2026)

This update makes the numbers the app shows you trustworthy, or clearly labelled
when they are not. Nothing here can place real orders; the app stays paper-only.

## 1. Real option prices (with honest fallbacks)

- Paper/live mode now pulls the real ATM option premium from Kite (LTP quote on
  the actual NFO/BFO contract) whenever your Kite session is connected. The old
  formula (`intrinsic + a fixed VIX number`) is only a fallback, and every trade
  is tagged with its premium source: `LIVE`, `KITE_HISTORICAL`, `MODELLED` or `MIXED`.
- Backtest can use real historical option candles via Kite when they are
  reachable. Known limitation, stated plainly: Kite's instrument dump only lists
  contracts that are alive today, so tokens for expired weekly contracts are
  usually not findable, and those days fall back to modelled premiums. The
  backtest result now reports exactly how many trades were modelled and adds a
  warning instead of silently faking precision.
- New module: `backend/option_prices.py`.

## 2. Real costs in P&L

Every paper trade and every backtested trade now pays:

- slippage (default 0.5% of premium per side, configurable),
- flat brokerage per order (default Rs 20, buy + sell),
- STT 0.1% on the sell side, exchange transaction charges (~0.035% NFO /
  ~0.0325% BFO), SEBI charges, 18% GST, 0.002% stamp duty on the buy side.

Trades carry a full charge breakdown (`charges`) plus `gross_pnl` alongside the
net `pnl`. The backtest response has a `costs` block with the totals and the
assumptions in plain English. New module: `backend/costs.py`. Set
`include_costs: false` on a backtest to compare against the old behavior.

## 3. Entry window bug fixed (live engine)

The 09:30–11:30 entry window existed in config and in the backtest but was
never checked by the live engine, which could enter trades at any 15-min tick.
It is now enforced: entries only inside the window. Exits (SL/TP/hard exit)
still run all session, as they should.

## 4. Real opening range + persistent kill switch

- Breakout reference is now the actual opening range (09:15–09:30 high/low by
  default, configurable via `opening_range_minutes`) instead of the previous
  candle's high/low. Applies to both backtest and live. The reason shown in the
  UI says "Opening range breakout/breakdown" when the OR is used, and falls back
  to the previous-candle check if the range is not available for a row. Set
  `use_opening_range: false` to get the old behavior.
- The daily-loss kill switch, daily P&L, trade counter, blocked directions and
  the open position are now persisted to `backend/state/runner_state.json` on
  every change and restored on startup. A server restart no longer resets the
  kill switch. State from a previous day is ignored automatically.

## New config keys (all optional, defaults shown)

```
use_opening_range: true
opening_range_minutes: 15
slippage_pct: 0.5
brokerage_per_order: 20.0
```

Backtest-only: `include_costs: true`, `option_price_source: "auto" | "modelled" | "kite"`.

## What this does NOT fix (read this)

- The synthetic data generator is still flattering to this strategy: it seeds
  volume and trends around the entry window, so synthetic backtests will show
  unrealistically high win rates. The backtest output now says so in a warning,
  but the generator itself is unchanged. Treat synthetic results as
  "does the plumbing work", never as "does the strategy work". Real judgment
  needs real data from your connected Kite account plus paper-mode time.
- Frontend is unchanged; the new fields (`costs`, `warnings`,
  `option_price_source`, `breakout_reference`, per-trade `charges`) are in the
  API payloads for the UI to surface later.

## Tests

- 39 new tests: `tests/test_costs.py`, `tests/test_opening_range.py`,
  `tests/test_scheduler_guards.py`, `tests/test_backtest_honesty.py`.
- The pre-existing DB-free unit tests in `tests/test_phase2_live_data.py` still
  pass (10 passed). The remaining pre-existing tests need a live MongoDB and
  the deployed preview URL and were not run here.
- Kite-dependent paths (live LTP, historical option candles, instrument dump
  caching) are written against the Kite Connect API but could not be executed
  without credentials; they fail safe (labelled MODELLED fallback) if anything
  is wrong.
