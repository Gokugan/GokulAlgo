import React, { useCallback, useState } from "react";
import { api } from "../lib/api";
import { toast } from "sonner";
import {
    Tabs, TabsList, TabsTrigger, TabsContent,
} from "../components/ui/tabs";
import { useTheme } from "../context/ThemeContext";
import { useApp } from "../context/AppContext";

import KpiCard, { BANDS } from "../components/KpiCard";
import SourcePill from "../components/SourcePill";
import TradeReplayModal from "../components/TradeReplayModal";

import BacktestConfigPanel from "../components/backtest/BacktestConfigPanel";
import BacktestOverviewTab from "../components/backtest/BacktestOverviewTab";
import BacktestRiskTab from "../components/backtest/BacktestRiskTab";
import BacktestRegimesTab from "../components/backtest/BacktestRegimesTab";
import BacktestTradesTab from "../components/backtest/BacktestTradesTab";
import BacktestStabilityTab from "../components/backtest/BacktestStabilityTab";
import { applyInsightAction as runInsightAction } from "../components/backtest/insightActions";

import { fmtNumber, fmtPct, fmtCompact, fmtPctCompact, pnlColor } from "../lib/format";

function presetToDays(id) {
    const map = { "1w": 7, "1m": 30, "3m": 90, "6m": 180, ytd: 60, "1y": 365, "2y": 730, max: 1825 };
    if (id === "ytd") {
        const now = new Date();
        const start = new Date(now.getFullYear(), 0, 1);
        return Math.max(7, Math.round((now - start) / 86400000));
    }
    return map[id] ?? 180;
}

export default function Backtest() {
    const { theme } = useTheme();
    const { status } = useApp();
    const activeAnchor = status?.spots?.[status?.active_instrument] || null;
    const gridColor = theme === "dark" ? "#2E364F" : "#E2E8F0";

    // strategy params
    const [params, setParams] = useState({
        instrument: "NIFTY 50",
        ema_period: 20,
        volume_multiplier: 1.5,
        adx_min: 20,
        vix_min: 13.0,
        sl_pct: 12,
        tp_pct: 20,
        max_trades_per_day: 2,
        capital: 100000,
        regime: "all",
    });

    // period state
    const [preset, setPreset] = useState("6m");
    const [fromDate, setFromDate] = useState(null);
    const [toDate, setToDate] = useState(null);
    const [eventFilters, setEventFilters] = useState([]);
    const [sessionFilter, setSessionFilter] = useState(null);

    const [result, setResult] = useState(null);
    const [prevResult, setPrevResult] = useState(null);
    const [loading, setLoading] = useState(false);
    const [activeTrade, setActiveTrade] = useState(null);
    const [tradeIdx, setTradeIdx] = useState(-1);

    const setParam = useCallback((k, v) => setParams((p) => ({ ...p, [k]: v })), []);

    const onPreset = useCallback((id) => {
        setPreset(id);
        setFromDate(null);
        setToDate(null);
    }, []);

    const onCustomRange = useCallback((f, t) => {
        setFromDate(f);
        setToDate(t);
        if (f && t) setPreset("custom");
    }, []);

    const onToggleEvent = useCallback((id) => {
        setEventFilters((arr) => (arr.includes(id) ? arr.filter((x) => x !== id) : [...arr, id]));
    }, []);

    const onClearEvents = useCallback(() => setEventFilters([]), []);

    const run = async () => {
        setLoading(true);
        try {
            const days = preset === "custom" ? null : presetToDays(preset);
            const payload = {
                ...params,
                period_days: days || 180,
                event_filters: eventFilters,
                session_filter: sessionFilter || undefined,
            };
            if (fromDate && toDate) {
                payload.from_date = fromDate.toISOString().slice(0, 10);
                payload.to_date = toDate.toISOString().slice(0, 10);
            }
            const r = await api.backtest(payload);
            setPrevResult(result);
            setResult(r);
            toast.success(`Backtest done — ${r.total_trades} trades · Sharpe ${r.sharpe_ratio}`);
        } catch (e) {
            toast.error(e.message);
        } finally {
            setLoading(false);
        }
    };

    const delta = useCallback(
        (key) => {
            if (!result || !prevResult) return null;
            return Number((result[key] - prevResult[key]).toFixed(3));
        },
        [result, prevResult],
    );

    const openTrade = useCallback(
        (idx) => {
            const arr = result?.trade_log_full || [];
            if (idx < 0 || idx >= arr.length) return;
            setTradeIdx(idx);
            setActiveTrade(arr[idx]);
        },
        [result],
    );

    const applyInsightAction = useCallback(
        (key) => runInsightAction(key, { setEventFilters, setParam }),
        [setParam],
    );

    return (
        <div className="space-y-6" data-testid="backtest-page">
            <div className="flex items-end justify-between flex-wrap gap-2">
                <div>
                    <div className="uppercase-label">Strategy lab</div>
                    <h1 className="text-2xl font-heading font-semibold tracking-tight mt-1">Backtest engine</h1>
                </div>
                <div className="flex items-center gap-3 text-[11px] font-mono text-muted-foreground" data-testid="bt-anchor-info">
                    {activeAnchor && (
                        <>
                            <span>Anchor {fmtNumber(activeAnchor.price, 0)}</span>
                            <SourcePill source={activeAnchor.source} compact />
                        </>
                    )}
                    {result && (
                        <>
                            <span className="text-foreground/40">·</span>
                            <span>Data:</span>
                            <SourcePill source={result.data_source} compact />
                            {result.data_source_detail === "LIVE_FUT" && result.futures_meta && (
                                <span
                                    data-testid="bt-fut-badge"
                                    title={`Front-month futures stitched · contracts: ${result.futures_meta.contracts.join(", ")} · coverage ${result.futures_meta.coverage_pct}% · back-adjusted: ${result.futures_meta.back_adjusted ? "yes" : "no"}`}
                                    className="px-1.5 py-0.5 rounded border border-brand/40 bg-brand/10 text-brand text-[10px] tracking-wider"
                                >
                                    FUT · {result.futures_meta.contracts.length} contracts · {result.futures_meta.coverage_pct}%
                                </span>
                            )}
                            {result.data_source_detail === "LIVE_SPOT" && (
                                <span className="px-1.5 py-0.5 rounded border border-warn/40 bg-warn/10 text-warn text-[10px] tracking-wider" data-testid="bt-spot-badge">
                                    SPOT
                                </span>
                            )}
                            <span>· Final ₹{Number(result.final_equity).toLocaleString("en-IN")} · {result.days_eligible}/{result.days_total} eligible days</span>
                        </>
                    )}
                </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-[320px_1fr] gap-6">
                <BacktestConfigPanel
                    params={params}
                    setParam={setParam}
                    preset={preset}
                    onPreset={onPreset}
                    fromDate={fromDate}
                    toDate={toDate}
                    onCustomRange={onCustomRange}
                    eventFilters={eventFilters}
                    onToggleEvent={onToggleEvent}
                    onClearEvents={onClearEvents}
                    sessionFilter={sessionFilter}
                    onSession={setSessionFilter}
                    matchedSessions={result?.days_eligible}
                    onRun={run}
                    loading={loading}
                />

                <section className="space-y-4 min-w-0">
                    {!result && (
                        <div className="metric-card text-center py-16">
                            <div className="uppercase-label">Awaiting input</div>
                            <div className="mt-2 text-sm text-muted-foreground">
                                Configure parameters on the left and click &quot;Run Backtest&quot; to simulate the strategy.
                            </div>
                        </div>
                    )}
                    {result && (
                        <>
                            <div className="grid grid-cols-1 md:grid-cols-3 gap-3" data-testid="bt-hero">
                                <KpiCard
                                    testId="kpi-sharpe"
                                    label="Sharpe Ratio"
                                    value={result.sharpe_ratio >= 100 ? fmtCompact(result.sharpe_ratio, 1) : fmtNumber(result.sharpe_ratio, 2)}
                                    accent={result.sharpe_ratio >= 1.0 ? "text-profit" : result.sharpe_ratio >= 0.5 ? "text-warn" : "text-loss"}
                                    delta={delta("sharpe_ratio")}
                                    tooltip="Annualised excess return divided by volatility. >1 deployable, >2 exceptional. Used by institutional allocators as the first gatekeeper metric."
                                    thresholdBand={{ value: Math.min(result.sharpe_ratio, 4), ...BANDS.sharpe }}
                                    size="lg"
                                />
                                <KpiCard
                                    testId="kpi-netreturn"
                                    label="Net Return"
                                    value={fmtPctCompact(result.net_return_pct, 2)}
                                    accent={pnlColor(result.net_return_pct)}
                                    delta={delta("net_return_pct")}
                                    tooltip="Total P&L expressed as % of starting capital."
                                    size="lg"
                                />
                                <KpiCard
                                    testId="kpi-maxdd"
                                    label="Max Drawdown"
                                    value={fmtPct(-result.max_drawdown_pct, 2)}
                                    accent="text-loss"
                                    delta={delta("max_drawdown_pct") !== null ? -delta("max_drawdown_pct") : null}
                                    tooltip="Largest peak-to-trough equity decline. The honest survival metric — bigger drawdowns require longer recoveries."
                                    thresholdBand={{ value: result.max_drawdown_pct, ...BANDS.drawdown }}
                                    size="lg"
                                />
                            </div>

                            <Tabs defaultValue="overview" className="w-full">
                                <TabsList data-testid="bt-tabs" className="bg-surface border border-border">
                                    <TabsTrigger value="overview" data-testid="tab-overview">Overview</TabsTrigger>
                                    <TabsTrigger value="risk" data-testid="tab-risk">Risk</TabsTrigger>
                                    <TabsTrigger value="regimes" data-testid="tab-regimes">Regimes</TabsTrigger>
                                    <TabsTrigger value="trades" data-testid="tab-trades">Trades</TabsTrigger>
                                    <TabsTrigger value="stability" data-testid="tab-stability">Stability</TabsTrigger>
                                </TabsList>

                                <TabsContent value="overview" className="mt-4">
                                    <BacktestOverviewTab
                                        result={result}
                                        gridColor={gridColor}
                                        delta={delta}
                                        applyInsightAction={applyInsightAction}
                                    />
                                </TabsContent>
                                <TabsContent value="risk" className="mt-4">
                                    <BacktestRiskTab result={result} gridColor={gridColor} />
                                </TabsContent>
                                <TabsContent value="regimes" className="mt-4">
                                    <BacktestRegimesTab result={result} />
                                </TabsContent>
                                <TabsContent value="trades" className="mt-4">
                                    <BacktestTradesTab result={result} onOpenTrade={openTrade} />
                                </TabsContent>
                                <TabsContent value="stability" className="mt-4">
                                    <BacktestStabilityTab result={result} gridColor={gridColor} />
                                </TabsContent>
                            </Tabs>
                        </>
                    )}
                </section>
            </div>

            <TradeReplayModal
                trade={activeTrade}
                onClose={() => { setActiveTrade(null); setTradeIdx(-1); }}
                onPrev={() => openTrade(tradeIdx - 1)}
                onNext={() => openTrade(tradeIdx + 1)}
                hasPrev={tradeIdx > 0}
                hasNext={tradeIdx >= 0 && tradeIdx < (result?.trade_log_full?.length || 0) - 1}
            />
        </div>
    );
}
