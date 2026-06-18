import React, { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { Label } from "../components/ui/label";
import { Input } from "../components/ui/input";
import { Slider } from "../components/ui/slider";
import {
    Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "../components/ui/select";
import {
    Tabs, TabsList, TabsTrigger, TabsContent,
} from "../components/ui/tabs";
import {
    ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid,
    PieChart, Pie, Cell, Legend, ScatterChart, Scatter, ZAxis, LineChart, Line,
} from "recharts";
import { Play, Loader2, MousePointerClick } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import PeriodFilter from "../components/PeriodFilter";
import KpiCard, { BANDS } from "../components/KpiCard";
import EquityOverlayChart from "../components/EquityOverlayChart";
import InsightsPanel from "../components/InsightsPanel";
import HealthScoreCard from "../components/HealthScoreCard";
import TradeReplayModal from "../components/TradeReplayModal";
import SourcePill from "../components/SourcePill";
import { useApp } from "../context/AppContext";
import { fmtINR, fmtNumber, fmtPct, fmtCompact, fmtPctCompact, pnlColor, signedINR } from "../lib/format";

const INST = {
    "NIFTY 50": { lot: 65, step: 50, exp: "Tuesday", exch: "NFO" },
    "SENSEX": { lot: 20, step: 100, exp: "Thursday", exch: "BFO" },
};
const WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"];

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

    const set = (k, v) => setParams((p) => ({ ...p, [k]: v }));
    const inst = INST[params.instrument];

    const onPreset = (id) => {
        setPreset(id);
        setFromDate(null);
        setToDate(null);
    };

    const onCustomRange = (f, t) => {
        setFromDate(f);
        setToDate(t);
        if (f && t) setPreset("custom");
    };

    const toggleEvent = (id) => {
        setEventFilters((arr) => arr.includes(id) ? arr.filter((x) => x !== id) : [...arr, id]);
    };

    const buildPayload = () => {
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
        return payload;
    };

    const run = async () => {
        setLoading(true);
        try {
            const r = await api.backtest(buildPayload());
            setPrevResult(result);
            setResult(r);
            toast.success(`Backtest done — ${r.total_trades} trades · Sharpe ${r.sharpe_ratio}`);
        } catch (e) { toast.error(e.message); }
        finally { setLoading(false); }
    };

    // Apply AI insight action — translates to a filter mutation
    const KNOWN_EVENT_FILTERS = new Set([
        "high_vix", "low_vix", "trending", "sideways", "bullish", "bearish",
        "expiry_week", "gap_up", "gap_down",
        "dow_0", "dow_1", "dow_2", "dow_3", "dow_4",
    ]);
    const applyInsightAction = (key) => {
        if (!key) return;
        if (key === "vix_high") {
            setEventFilters((arr) => Array.from(new Set([...arr.filter((x) => x !== "low_vix"), "high_vix"])));
            toast.success("Filter applied: High VIX > 18");
        } else if (key === "vix_low") {
            setEventFilters((arr) => Array.from(new Set([...arr.filter((x) => x !== "high_vix"), "low_vix"])));
            toast.success("Filter applied: Low VIX < 13");
        } else if (key === "expiry_only") {
            setEventFilters((arr) => Array.from(new Set([...arr, "expiry_week"])));
            toast.success("Filter applied: Expiry weeks");
        } else if (key.startsWith("skip_weekday_")) {
            const idx = parseInt(key.split("_")[2]);
            const keep = [0, 1, 2, 3, 4].filter((d) => d !== idx).map((d) => `dow_${d}`);
            setEventFilters((arr) => Array.from(new Set([...arr.filter((x) => !x.startsWith("dow_")), ...keep])));
            toast.success(`Filter applied: skip ${WEEKDAY_NAMES[idx]}`);
        } else if (key.startsWith("regime_")) {
            const r = key.replace("regime_", "");
            if (["trending", "sideways", "high_vix"].includes(r)) {
                setEventFilters((arr) => Array.from(new Set([
                    ...arr.filter((x) => !["trending", "sideways", "high_vix"].includes(x)),
                    r,
                ])));
                toast.success(`Filter applied: ${r.replace("_", " ")} regime`);
            }
        } else if (key.startsWith("reduce_")) {
            const r = key.replace("reduce_", "");
            if (["trending", "sideways", "high_vix"].includes(r)) {
                // exclude the regime by selecting the other two
                const others = ["trending", "sideways", "high_vix"].filter((x) => x !== r);
                setEventFilters((arr) => Array.from(new Set([
                    ...arr.filter((x) => !["trending", "sideways", "high_vix"].includes(x)),
                    ...others,
                ])));
                toast.success(`Reducing exposure to ${r.replace("_", " ")} regime`);
            }
        } else if (key === "volume_2x") {
            set("volume_multiplier", 2.0);
            toast.success("Volume multiplier raised to 2.0×");
        } else if (KNOWN_EVENT_FILTERS.has(key)) {
            // direct event-filter id
            setEventFilters((arr) => Array.from(new Set([...arr, key])));
            toast.success(`Filter applied: ${key.replace("_", " ")}`);
        } else {
            toast.message("Insight noted — adjust parameters manually");
        }
    };

    const monthly = result?.monthly_pnl?.map((m) => ({ ...m, color: m.pnl_pct >= 0 ? "#00C07F" : "#E85B5B" })) || [];
    const grid = theme === "dark" ? "#2E364F" : "#E2E8F0";

    // delta calc
    const delta = (key) => {
        if (!result || !prevResult) return null;
        return Number((result[key] - prevResult[key]).toFixed(3));
    };

    const openTrade = (idx) => {
        const arr = result?.trade_log_full || [];
        if (idx < 0 || idx >= arr.length) return;
        setTradeIdx(idx);
        setActiveTrade(arr[idx]);
    };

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
                            <span>· Final ₹{Number(result.final_equity).toLocaleString("en-IN")} · {result.days_eligible}/{result.days_total} eligible days</span>
                        </>
                    )}
                </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-[320px_1fr] gap-6">
                {/* -------- LEFT CONFIG PANEL -------- */}
                <aside className="space-y-4" data-testid="backtest-config-panel">
                    <div className="metric-card space-y-4">
                        <div>
                            <Label className="uppercase-label">Instrument</Label>
                            <div className="grid grid-cols-2 gap-2 mt-2">
                                {["NIFTY 50", "SENSEX"].map((n) => (
                                    <button
                                        key={n}
                                        data-testid={`bt-inst-${n.replace(/\s+/g, "-").toLowerCase()}`}
                                        onClick={() => set("instrument", n)}
                                        className={`p-2 rounded-md border text-[11px] font-mono uppercase tracking-wider transition-colors ${
                                            params.instrument === n
                                                ? "border-brand bg-brand/10 text-brand"
                                                : "border-border hover:border-muted-foreground"
                                        }`}
                                    >{n}</button>
                                ))}
                            </div>
                            <div className="mt-2 text-[10px] text-muted-foreground font-mono">
                                Lot {inst.lot} · Step ₹{inst.step} · {inst.exp} · {inst.exch}
                            </div>
                        </div>
                    </div>

                    <div className="metric-card">
                        <PeriodFilter
                            preset={preset}
                            onPreset={onPreset}
                            fromDate={fromDate}
                            toDate={toDate}
                            onCustomRange={onCustomRange}
                            eventFilters={eventFilters}
                            onToggleEvent={toggleEvent}
                            onClearEvents={() => setEventFilters([])}
                            sessionFilter={sessionFilter}
                            onSession={setSessionFilter}
                            matchedSessions={result?.days_eligible}
                        />
                    </div>

                    <div className="metric-card space-y-4">
                        <div className="uppercase-label">Strategy parameters</div>
                        <SliderField label={`EMA period: ${params.ema_period}`}
                                     value={params.ema_period} min={10} max={50} step={5}
                                     onChange={(v) => set("ema_period", v)} testId="bt-ema" />
                        <SliderField label={`Volume multiplier: ${Number(params.volume_multiplier).toFixed(1)}×`}
                                     value={params.volume_multiplier} min={1.0} max={2.5} step={0.1}
                                     onChange={(v) => set("volume_multiplier", v)} testId="bt-vol" />
                        <SliderField label={`ADX min: ${params.adx_min}`}
                                     value={params.adx_min} min={0} max={30} step={5}
                                     onChange={(v) => set("adx_min", v)} testId="bt-adx" />
                        <div>
                            <Label className="uppercase-label">VIX min</Label>
                            <Input type="number" value={params.vix_min}
                                   onChange={(e) => set("vix_min", parseFloat(e.target.value) || 0)}
                                   className="mt-1.5" data-testid="bt-vix" />
                        </div>
                        <SliderField label={`Stop loss: ${params.sl_pct}%`}
                                     value={params.sl_pct} min={5} max={25} step={1}
                                     onChange={(v) => set("sl_pct", v)} testId="bt-sl" />
                        <SliderField label={`Target: ${params.tp_pct}%`}
                                     value={params.tp_pct} min={10} max={50} step={1}
                                     onChange={(v) => set("tp_pct", v)} testId="bt-tp" />
                        <div>
                            <Label className="uppercase-label">Max trades/day</Label>
                            <Select value={String(params.max_trades_per_day)}
                                    onValueChange={(v) => set("max_trades_per_day", parseInt(v))}>
                                <SelectTrigger className="mt-1.5" data-testid="bt-maxtrades"><SelectValue /></SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="1">1</SelectItem>
                                    <SelectItem value="2">2</SelectItem>
                                    <SelectItem value="3">3</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>
                        <div>
                            <Label className="uppercase-label">Capital (₹)</Label>
                            <Input type="number" value={params.capital}
                                   onChange={(e) => set("capital", parseFloat(e.target.value) || 0)}
                                   className="mt-1.5 font-mono" data-testid="bt-capital" />
                        </div>
                    </div>

                    <Button onClick={run} disabled={loading} className="w-full" data-testid="bt-run">
                        {loading ? <Loader2 className="animate-spin mr-2" size={14} /> : <Play size={14} className="mr-2" />}
                        Run Backtest
                    </Button>
                </aside>

                {/* -------- RIGHT RESULTS -------- */}
                <section className="space-y-4 min-w-0">
                    {!result && (
                        <div className="metric-card text-center py-16">
                            <div className="uppercase-label">Awaiting input</div>
                            <div className="mt-2 text-sm text-muted-foreground">
                                Configure parameters on the left and click "Run Backtest" to simulate the strategy.
                            </div>
                        </div>
                    )}
                    {result && (
                        <>
                            {/* HERO band — 3 decision metrics + AI verdict */}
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

                            {/* Tabs */}
                            <Tabs defaultValue="overview" className="w-full">
                                <TabsList data-testid="bt-tabs" className="bg-surface border border-border">
                                    <TabsTrigger value="overview" data-testid="tab-overview">Overview</TabsTrigger>
                                    <TabsTrigger value="risk" data-testid="tab-risk">Risk</TabsTrigger>
                                    <TabsTrigger value="regimes" data-testid="tab-regimes">Regimes</TabsTrigger>
                                    <TabsTrigger value="trades" data-testid="tab-trades">Trades</TabsTrigger>
                                    <TabsTrigger value="stability" data-testid="tab-stability">Stability</TabsTrigger>
                                </TabsList>

                                {/* ---------- OVERVIEW ---------- */}
                                <TabsContent value="overview" className="space-y-4 mt-4">
                                    <div className="grid grid-cols-1 lg:grid-cols-[1fr_340px] gap-4">
                                        <div className="metric-card">
                                            <div className="flex items-center justify-between mb-3">
                                                <div className="uppercase-label">Equity curve · drawdown · benchmark</div>
                                                <div className="text-[10px] font-mono text-muted-foreground">brush below to zoom</div>
                                            </div>
                                            <EquityOverlayChart
                                                equity={result.equity_curve}
                                                drawdown={result.drawdown_series}
                                                benchmark={result.benchmark_curve}
                                                regimeRibbon={result.regime_ribbon}
                                                capital={result.capital}
                                                height={340}
                                            />
                                        </div>
                                        <div className="space-y-4">
                                            <HealthScoreCard health={result.health_score} />
                                        </div>
                                    </div>
                                    {/* full-width KPI grid */}
                                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                                        <KpiCard testId="kpi-pf" label="Profit factor"
                                            value={result.profit_factor >= 100 ? fmtCompact(result.profit_factor, 1) : fmtNumber(result.profit_factor, 2)}
                                            accent={result.profit_factor >= 1.5 ? "text-profit" : "text-loss"}
                                            tooltip="Gross wins ÷ gross losses. >2 = strong, <1 = losing."
                                            thresholdBand={{ value: Math.min(result.profit_factor, 5), ...BANDS.profit_factor }}
                                        />
                                        <KpiCard testId="kpi-wr" label="Win rate"
                                            value={fmtPct(result.win_rate, 1)}
                                            accent={result.win_rate >= 50 ? "text-profit" : "text-loss"}
                                            tooltip="Share of trades closed in profit. Should be evaluated alongside RR ratio."
                                            thresholdBand={{ value: result.win_rate, ...BANDS.win_rate }}
                                        />
                                        <KpiCard testId="kpi-total" label="Total trades" value={result.total_trades}
                                            tooltip="Number of executed trades. Below 30 trades, statistical significance is limited." />
                                        <KpiCard testId="kpi-rr" label="RR ratio"
                                            value={result.rr_ratio >= 100 ? fmtCompact(result.rr_ratio, 1) : fmtNumber(result.rr_ratio, 2)}
                                            tooltip="Avg win % ÷ avg loss %. Tells you how lopsided each side of the distribution is." />
                                        <KpiCard testId="kpi-expectancy" label="Expectancy / trade"
                                            value={`${fmtNumber(result.expectancy_per_trade, 2)}%`}
                                            accent={pnlColor(result.expectancy_per_trade)}
                                            tooltip="(WR × avg-win) − (loss-rate × avg-loss). Positive = profitable edge per trade." />
                                        <KpiCard testId="kpi-avghold" label="Avg hold" value={`${fmtNumber(result.avg_hold_minutes, 0)}m`}
                                            tooltip="Average minutes a position is held." />
                                        <KpiCard testId="kpi-expo" label="Exposure" value={`${fmtNumber(result.exposure_pct, 1)}%`}
                                            tooltip="Share of trading days a position was held. Lower = more capital-efficient." />
                                        <KpiCard testId="kpi-cagr" label="CAGR"
                                            value={fmtPctCompact(result.cagr_pct, 2)}
                                            accent={pnlColor(result.cagr_pct)}
                                            tooltip="Compound annual growth rate based on the simulated period. Synthetic data can produce extreme values — interpret as a relative indicator." />
                                    </div>
                                    {/* Insights — full width */}
                                    <InsightsPanel insights={result.insights} onApplyAction={applyInsightAction} />
                                    {/* monthly + win/loss */}
                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                        <div className="metric-card">
                                            <div className="uppercase-label mb-3">Monthly P&amp;L %</div>
                                            <ResponsiveContainer width="100%" height={220}>
                                                <BarChart data={monthly} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
                                                    <CartesianGrid stroke={grid} strokeDasharray="2 4" vertical={false} />
                                                    <XAxis dataKey="month" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                                                    <YAxis tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} tickFormatter={(v) => `${v}%`} />
                                                    <Tooltip formatter={(v) => [`${v}%`, "P&L"]} />
                                                    <Bar dataKey="pnl_pct">
                                                        {monthly.map((m, i) => <Cell key={i} fill={m.color} />)}
                                                    </Bar>
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                        <div className="metric-card">
                                            <div className="uppercase-label mb-3">Wins vs Losses</div>
                                            <ResponsiveContainer width="100%" height={220}>
                                                <PieChart>
                                                    <Pie data={[
                                                        { name: "Wins", value: result.win_count },
                                                        { name: "Losses", value: result.loss_count },
                                                    ]} dataKey="value" innerRadius={50} outerRadius={80} paddingAngle={2}>
                                                        <Cell fill="#00C07F" />
                                                        <Cell fill="#E85B5B" />
                                                    </Pie>
                                                    <Legend wrapperStyle={{ fontSize: 11 }} />
                                                    <Tooltip />
                                                </PieChart>
                                            </ResponsiveContainer>
                                        </div>
                                    </div>
                                </TabsContent>

                                {/* ---------- RISK ---------- */}
                                <TabsContent value="risk" className="space-y-4 mt-4">
                                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                                        <KpiCard testId="kpi-sortino" label="Sortino"
                                            value={result.sortino_ratio >= 100 ? fmtCompact(result.sortino_ratio, 1) : fmtNumber(result.sortino_ratio, 2)}
                                            tooltip="Downside-only Sharpe. Penalises only negative volatility."
                                            thresholdBand={{ value: Math.min(result.sortino_ratio, 6), ...BANDS.sortino }} />
                                        <KpiCard testId="kpi-calmar" label="Calmar"
                                            value={result.calmar_ratio >= 100 ? fmtCompact(result.calmar_ratio, 1) : fmtNumber(result.calmar_ratio, 2)}
                                            tooltip="Net return ÷ max drawdown. Growth per unit of pain."
                                            thresholdBand={{ value: Math.min(result.calmar_ratio, 6), ...BANDS.calmar }} />
                                        <KpiCard testId="kpi-recovery" label="Recovery factor"
                                            value={result.recovery_factor >= 1000 ? fmtCompact(result.recovery_factor, 1) : fmtNumber(result.recovery_factor, 2)}
                                            tooltip="Net profit ÷ max drawdown in ₹. >5 = quick recoveries." />
                                        <KpiCard testId="kpi-maxdddur" label="Max DD duration"
                                            value={`${result.max_dd_duration_days}d`}
                                            tooltip="Longest stretch in days where equity was below a prior peak. Psychological tolerance." />
                                        <KpiCard testId="kpi-avgdddur" label="Avg DD duration"
                                            value={`${result.avg_dd_duration_days}d`}
                                            tooltip="Average length of drawdown spells." />
                                        <KpiCard testId="kpi-mae" label="Avg MAE"
                                            value={`${result.avg_mae_pct}%`} accent="text-loss"
                                            tooltip="Max Adverse Excursion — how deep winners went red before recovering." />
                                        <KpiCard testId="kpi-mfe" label="Avg MFE"
                                            value={`${result.avg_mfe_pct}%`} accent="text-profit"
                                            tooltip="Max Favorable Excursion — peak unrealised P&L of trades." />
                                        <KpiCard testId="kpi-streak" label="Max losing streak"
                                            value={result.max_consecutive_losses}
                                            accent="text-loss"
                                            tooltip="Longest run of consecutive losses." />
                                    </div>

                                    {/* drawdown waterfall */}
                                    <div className="metric-card">
                                        <div className="uppercase-label mb-3">Top drawdowns</div>
                                        <ResponsiveContainer width="100%" height={220}>
                                            <BarChart data={result.drawdown_waterfall.map((d, i) => ({ ...d, name: `DD${i + 1}` }))} layout="vertical">
                                                <CartesianGrid stroke={grid} strokeDasharray="2 4" horizontal={false} />
                                                <XAxis type="number" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} tickFormatter={(v) => `${v}%`} />
                                                <YAxis type="category" dataKey="name" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                                                <Tooltip formatter={(v, n, p) => [`${v}% · ${p.payload.duration}d`, "Drawdown"]} />
                                                <Bar dataKey="dd_pct" fill="#E85B5B" />
                                            </BarChart>
                                        </ResponsiveContainer>
                                    </div>

                                    {/* MAE/MFE scatter */}
                                    <div className="metric-card">
                                        <div className="uppercase-label mb-3">MAE × MFE scatter (per trade)</div>
                                        <ResponsiveContainer width="100%" height={260}>
                                            <ScatterChart margin={{ top: 10, right: 16, bottom: 28, left: 0 }}>
                                                <CartesianGrid stroke={grid} strokeDasharray="2 4" />
                                                <XAxis type="number" dataKey="mae_pct" name="MAE %" tick={{ fontSize: 10, fill: "#94A3B8" }} tickFormatter={(v) => `${v}%`} label={{ value: "MAE %", position: "insideBottom", fill: "#94A3B8", fontSize: 10 }} />
                                                <YAxis type="number" dataKey="mfe_pct" name="MFE %" tick={{ fontSize: 10, fill: "#94A3B8" }} tickFormatter={(v) => `${v}%`} label={{ value: "MFE %", angle: -90, position: "insideLeft", fill: "#94A3B8", fontSize: 10 }} />
                                                <ZAxis range={[40, 40]} />
                                                <Tooltip cursor={{ strokeDasharray: "3 3" }} />
                                                <Scatter name="Wins" data={(result.trade_log_full || []).filter((t) => t.pnl > 0).map((t) => ({ mae_pct: t.mae_pct, mfe_pct: t.mfe_pct }))} fill="#00C07F" />
                                                <Scatter name="Losses" data={(result.trade_log_full || []).filter((t) => t.pnl <= 0).map((t) => ({ mae_pct: t.mae_pct, mfe_pct: t.mfe_pct }))} fill="#E85B5B" />
                                            </ScatterChart>
                                        </ResponsiveContainer>
                                    </div>
                                </TabsContent>

                                {/* ---------- REGIMES ---------- */}
                                <TabsContent value="regimes" className="space-y-4 mt-4">
                                    <div className="metric-card">
                                        <div className="uppercase-label mb-3">Regime breakdown</div>
                                        <table className="w-full text-sm">
                                            <thead>
                                                <tr>
                                                    <th className="text-left uppercase-label py-1">Regime</th>
                                                    <th className="text-right uppercase-label py-1">Win rate</th>
                                                    <th className="text-right uppercase-label py-1">Trades</th>
                                                    <th className="text-right uppercase-label py-1">P&amp;L</th>
                                                    <th className="text-right uppercase-label py-1">Contribution</th>
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {Object.entries(result.regime_breakdown).map(([k, v]) => (
                                                    <tr key={k} className="border-t border-border/40">
                                                        <td className="py-2 capitalize">{k.replace("_", " ")}</td>
                                                        <td className="py-2 text-right font-mono">{v.win_rate}%</td>
                                                        <td className="py-2 text-right font-mono">{v.trades}</td>
                                                        <td className={`py-2 text-right font-mono ${pnlColor(v.pnl)}`}>{signedINR(v.pnl)}</td>
                                                        <td className={`py-2 text-right font-mono ${pnlColor(v.contribution_pct)}`}>{v.contribution_pct}%</td>
                                                    </tr>
                                                ))}
                                            </tbody>
                                        </table>
                                    </div>
                                    {/* weekday × hour heatmap */}
                                    <div className="metric-card">
                                        <div className="uppercase-label mb-3">Weekday × Hour avg P&amp;L</div>
                                        <WeekdayHourHeatmap data={result.weekday_hour_heatmap || []} />
                                    </div>
                                </TabsContent>

                                {/* ---------- TRADES ---------- */}
                                <TabsContent value="trades" className="space-y-4 mt-4">
                                    <div className="metric-card">
                                        <div className="flex items-center justify-between mb-3">
                                            <div className="uppercase-label">Trade log ({result.trade_log_full?.length || 0})</div>
                                            <div className="text-[10px] text-muted-foreground flex items-center gap-1">
                                                <MousePointerClick size={11} /> click any row to replay
                                            </div>
                                        </div>
                                        <div className="overflow-x-auto">
                                            <table className="w-full text-sm">
                                                <thead>
                                                    <tr className="text-left">
                                                        <th className="px-3 py-2 uppercase-label">#</th>
                                                        <th className="px-3 py-2 uppercase-label">Date</th>
                                                        <th className="px-3 py-2 uppercase-label">Entry</th>
                                                        <th className="px-3 py-2 uppercase-label">Exit</th>
                                                        <th className="px-3 py-2 uppercase-label">Type</th>
                                                        <th className="px-3 py-2 uppercase-label text-right">Entry ₹</th>
                                                        <th className="px-3 py-2 uppercase-label text-right">Exit ₹</th>
                                                        <th className="px-3 py-2 uppercase-label text-right">P&amp;L</th>
                                                        <th className="px-3 py-2 uppercase-label text-right">MAE</th>
                                                        <th className="px-3 py-2 uppercase-label text-right">MFE</th>
                                                        <th className="px-3 py-2 uppercase-label">Reason</th>
                                                    </tr>
                                                </thead>
                                                <tbody>
                                                    {(result.trade_log_full || []).map((t, i) => (
                                                        <tr key={i}
                                                            data-testid={`bt-trade-row-${i}`}
                                                            onClick={() => openTrade(i)}
                                                            className={`border-t border-border/40 cursor-pointer hover:bg-surface-hover transition-colors ${t.pnl > 0 ? "" : ""}`}>
                                                            <td className="px-3 py-2 font-mono text-[10px] text-muted-foreground">{i + 1}</td>
                                                            <td className="px-3 py-2 font-mono text-xs">{t.date}</td>
                                                            <td className="px-3 py-2 font-mono text-xs">{t.entry_time_str}</td>
                                                            <td className="px-3 py-2 font-mono text-xs">{t.exit_time_str}</td>
                                                            <td className={`px-3 py-2 font-mono text-xs font-semibold ${t.type === "CE" ? "text-profit" : "text-loss"}`}>{t.type}</td>
                                                            <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.entry_price, 2)}</td>
                                                            <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.exit_price, 2)}</td>
                                                            <td className={`px-3 py-2 text-right font-mono font-semibold ${pnlColor(t.pnl)}`}>{signedINR(t.pnl)}</td>
                                                            <td className="px-3 py-2 text-right font-mono text-loss/80 text-xs">{t.mae_pct}%</td>
                                                            <td className="px-3 py-2 text-right font-mono text-profit/80 text-xs">{t.mfe_pct}%</td>
                                                            <td className="px-3 py-2 text-xs">{t.exit_reason}</td>
                                                        </tr>
                                                    ))}
                                                </tbody>
                                            </table>
                                        </div>
                                    </div>
                                </TabsContent>

                                {/* ---------- STABILITY ---------- */}
                                <TabsContent value="stability" className="space-y-4 mt-4">
                                    <div className="metric-card">
                                        <div className="uppercase-label mb-3">Rolling 30-day Sharpe</div>
                                        <ResponsiveContainer width="100%" height={240}>
                                            <LineChart data={result.rolling_sharpe}>
                                                <CartesianGrid stroke={grid} strokeDasharray="2 4" vertical={false} />
                                                <XAxis dataKey="idx" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                                                <YAxis tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                                                <Tooltip formatter={(v) => [v, "Sharpe"]} />
                                                <Line type="monotone" dataKey="value" stroke="#4B8BF5" strokeWidth={1.7} dot={false} />
                                            </LineChart>
                                        </ResponsiveContainer>
                                    </div>
                                    <div className="metric-card">
                                        <div className="uppercase-label mb-3">Rolling 20-day volatility (annualised)</div>
                                        <ResponsiveContainer width="100%" height={240}>
                                            <LineChart data={result.rolling_volatility}>
                                                <CartesianGrid stroke={grid} strokeDasharray="2 4" vertical={false} />
                                                <XAxis dataKey="idx" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                                                <YAxis tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} tickFormatter={(v) => `${v}%`} />
                                                <Tooltip formatter={(v) => [`${v}%`, "Volatility"]} />
                                                <Line type="monotone" dataKey="value" stroke="#F5A623" strokeWidth={1.7} dot={false} />
                                            </LineChart>
                                        </ResponsiveContainer>
                                    </div>
                                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                                        <KpiCard testId="kpi-skew" label="Return skew" value={fmtNumber(result.skew, 2)}
                                            tooltip="Asymmetry of trade-return distribution. Positive = larger wins than losses." />
                                        <KpiCard testId="kpi-kurt" label="Kurtosis" value={fmtNumber(result.kurtosis, 2)}
                                            tooltip="Tail-thickness of return distribution. >3 = fat tails (more outliers)." />
                                        <KpiCard testId="kpi-maxwin" label="Max win streak" value={result.max_consecutive_wins} accent="text-profit" />
                                        <KpiCard testId="kpi-eligible" label="Eligible days" value={`${result.days_eligible}/${result.days_total}`}
                                            tooltip="Days that matched all active filters." />
                                    </div>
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

function SliderField({ label, value, min, max, step, onChange, testId }) {
    return (
        <div data-testid={testId}>
            <Label className="uppercase-label">{label}</Label>
            <Slider className="mt-3" value={[value]} min={min} max={max} step={step}
                    onValueChange={(v) => onChange(v[0])} />
        </div>
    );
}

function WeekdayHourHeatmap({ data }) {
    // build matrix [weekday][hour] of avg_pnl
    const hours = Array.from({ length: 7 }, (_, i) => 9 + i); // 9..15
    const matrix = {};
    let mn = 0, mx = 0;
    for (const d of data) {
        matrix[`${d.weekday}_${d.hour}`] = d;
        mn = Math.min(mn, d.avg_pnl);
        mx = Math.max(mx, d.avg_pnl);
    }
    const colorFor = (v) => {
        if (!v && v !== 0) return "transparent";
        if (v > 0) {
            const t = Math.min(1, v / (mx || 1));
            return `rgba(0, 192, 127, ${0.15 + t * 0.7})`;
        } else if (v < 0) {
            const t = Math.min(1, v / (mn || -1));
            return `rgba(232, 91, 91, ${0.15 + t * 0.7})`;
        }
        return "rgba(148,163,184,0.1)";
    };
    return (
        <div className="overflow-x-auto" data-testid="weekday-hour-heatmap">
            <table className="text-[11px] font-mono">
                <thead>
                    <tr>
                        <th></th>
                        {hours.map((h) => (
                            <th key={h} className="px-2 py-1 uppercase-label">{h}:00</th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {WEEKDAY_NAMES.map((wn, w) => (
                        <tr key={wn}>
                            <td className="px-2 py-1 uppercase-label">{wn}</td>
                            {hours.map((h) => {
                                const c = matrix[`${w}_${h}`];
                                const v = c?.avg_pnl ?? null;
                                const n = c?.trades ?? 0;
                                return (
                                    <td key={h} className="p-0">
                                        <div
                                            className="w-14 h-9 flex flex-col items-center justify-center border border-border/40 rounded"
                                            style={{ background: colorFor(v) }}
                                            title={`${n} trades · avg ₹${v?.toFixed(0) ?? "—"}`}
                                        >
                                            <span className={`${v > 0 ? "text-profit" : v < 0 ? "text-loss" : "text-muted-foreground"}`}>
                                                {n > 0 ? `${v > 0 ? "+" : ""}${Math.round(v)}` : "·"}
                                            </span>
                                            <span className="text-[9px] text-muted-foreground">{n || ""}</span>
                                        </div>
                                    </td>
                                );
                            })}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}
