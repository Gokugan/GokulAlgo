import React, { useMemo } from "react";
import {
    ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid,
    PieChart, Pie, Cell, Legend,
} from "recharts";
import KpiCard, { BANDS } from "../KpiCard";
import EquityOverlayChart from "../EquityOverlayChart";
import InsightsPanel from "../InsightsPanel";
import HealthScoreCard from "../HealthScoreCard";
import { fmtNumber, fmtPct, fmtCompact, fmtPctCompact, pnlColor } from "../../lib/format";

export default function BacktestOverviewTab({ result, gridColor, delta, applyInsightAction }) {
    const monthly = useMemo(
        () => (result.monthly_pnl || []).map((m) => ({
            ...m, color: m.pnl_pct >= 0 ? "#00C07F" : "#E85B5B",
        })),
        [result.monthly_pnl],
    );

    const winLossData = useMemo(
        () => [
            { name: "Wins", value: result.win_count },
            { name: "Losses", value: result.loss_count },
        ],
        [result.win_count, result.loss_count],
    );

    return (
        <div className="space-y-4">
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

            <InsightsPanel insights={result.insights} onApplyAction={applyInsightAction} />

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="metric-card">
                    <div className="uppercase-label mb-3">Monthly P&amp;L %</div>
                    <ResponsiveContainer width="100%" height={220}>
                        <BarChart data={monthly} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
                            <CartesianGrid stroke={gridColor} strokeDasharray="2 4" vertical={false} />
                            <XAxis dataKey="month" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                            <YAxis tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} tickFormatter={(v) => `${v}%`} />
                            <Tooltip formatter={(v) => [`${v}%`, "P&L"]} />
                            <Bar dataKey="pnl_pct">
                                {monthly.map((m) => <Cell key={m.month} fill={m.color} />)}
                            </Bar>
                        </BarChart>
                    </ResponsiveContainer>
                </div>
                <div className="metric-card">
                    <div className="uppercase-label mb-3">Wins vs Losses</div>
                    <ResponsiveContainer width="100%" height={220}>
                        <PieChart>
                            <Pie data={winLossData} dataKey="value" innerRadius={50} outerRadius={80} paddingAngle={2}>
                                <Cell fill="#00C07F" />
                                <Cell fill="#E85B5B" />
                            </Pie>
                            <Legend wrapperStyle={{ fontSize: 11 }} />
                            <Tooltip />
                        </PieChart>
                    </ResponsiveContainer>
                </div>
            </div>
        </div>
    );
}
