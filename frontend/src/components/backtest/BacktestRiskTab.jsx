import React, { useMemo } from "react";
import {
    ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid,
    ScatterChart, Scatter, ZAxis,
} from "recharts";
import KpiCard, { BANDS } from "../KpiCard";
import { fmtNumber, fmtCompact } from "../../lib/format";

export default function BacktestRiskTab({ result, gridColor }) {
    const waterfallData = useMemo(
        () => (result.drawdown_waterfall || []).map((d, i) => ({ ...d, name: `DD${i + 1}` })),
        [result.drawdown_waterfall],
    );

    const scatterData = useMemo(() => {
        const all = result.trade_log_full || [];
        return {
            wins: all.filter((t) => t.pnl > 0).map((t) => ({ mae_pct: t.mae_pct, mfe_pct: t.mfe_pct })),
            losses: all.filter((t) => t.pnl <= 0).map((t) => ({ mae_pct: t.mae_pct, mfe_pct: t.mfe_pct })),
        };
    }, [result.trade_log_full]);

    return (
        <div className="space-y-4">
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

            <div className="metric-card">
                <div className="uppercase-label mb-3">Top drawdowns</div>
                <ResponsiveContainer width="100%" height={220}>
                    <BarChart data={waterfallData} layout="vertical">
                        <CartesianGrid stroke={gridColor} strokeDasharray="2 4" horizontal={false} />
                        <XAxis type="number" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} tickFormatter={(v) => `${v}%`} />
                        <YAxis type="category" dataKey="name" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                        <Tooltip formatter={(v, n, payload) => [`${v}% · ${payload.payload.duration}d`, "Drawdown"]} />
                        <Bar dataKey="dd_pct" fill="#E85B5B" />
                    </BarChart>
                </ResponsiveContainer>
            </div>

            <div className="metric-card">
                <div className="uppercase-label mb-3">MAE × MFE scatter (per trade)</div>
                <ResponsiveContainer width="100%" height={260}>
                    <ScatterChart margin={{ top: 10, right: 16, bottom: 28, left: 0 }}>
                        <CartesianGrid stroke={gridColor} strokeDasharray="2 4" />
                        <XAxis type="number" dataKey="mae_pct" name="MAE %" tick={{ fontSize: 10, fill: "#94A3B8" }} tickFormatter={(v) => `${v}%`} label={{ value: "MAE %", position: "insideBottom", fill: "#94A3B8", fontSize: 10 }} />
                        <YAxis type="number" dataKey="mfe_pct" name="MFE %" tick={{ fontSize: 10, fill: "#94A3B8" }} tickFormatter={(v) => `${v}%`} label={{ value: "MFE %", angle: -90, position: "insideLeft", fill: "#94A3B8", fontSize: 10 }} />
                        <ZAxis range={[40, 40]} />
                        <Tooltip cursor={{ strokeDasharray: "3 3" }} />
                        <Scatter name="Wins" data={scatterData.wins} fill="#00C07F" />
                        <Scatter name="Losses" data={scatterData.losses} fill="#E85B5B" />
                    </ScatterChart>
                </ResponsiveContainer>
            </div>
        </div>
    );
}
