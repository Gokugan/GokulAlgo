import React from "react";
import {
    ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid,
} from "recharts";
import KpiCard from "../KpiCard";
import { fmtNumber } from "../../lib/format";

export default function BacktestStabilityTab({ result, gridColor }) {
    return (
        <div className="space-y-4">
            <div className="metric-card">
                <div className="uppercase-label mb-3">Rolling 30-day Sharpe</div>
                <ResponsiveContainer width="100%" height={240}>
                    <LineChart data={result.rolling_sharpe}>
                        <CartesianGrid stroke={gridColor} strokeDasharray="2 4" vertical={false} />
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
                        <CartesianGrid stroke={gridColor} strokeDasharray="2 4" vertical={false} />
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
        </div>
    );
}
