import React from "react";
import {
    ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine, LineChart, Line,
} from "recharts";
import { useTheme } from "../context/ThemeContext";

export function EquityChart({ data = [], capital = 100000, height = 220, type = "area" }) {
    const { theme } = useTheme();
    const grid = theme === "dark" ? "#2E364F" : "#E2E8F0";
    const chartData = data.map((v, i) => ({ idx: i, equity: v }));
    if (chartData.length === 0) {
        return (
            <div className="h-[220px] flex items-center justify-center text-sm text-muted-foreground border border-dashed border-border rounded-md">
                No equity data yet.
            </div>
        );
    }
    const ChartType = type === "line" ? LineChart : AreaChart;
    return (
        <ResponsiveContainer width="100%" height={height}>
            <ChartType data={chartData} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
                <defs>
                    <linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#4B8BF5" stopOpacity={0.35} />
                        <stop offset="100%" stopColor="#4B8BF5" stopOpacity={0} />
                    </linearGradient>
                </defs>
                <CartesianGrid stroke={grid} strokeDasharray="2 4" vertical={false} />
                <XAxis dataKey="idx" tick={{ fontSize: 10, fill: "#94A3B8", fontFamily: "JetBrains Mono" }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 10, fill: "#94A3B8", fontFamily: "JetBrains Mono" }} axisLine={false} tickLine={false} width={60}
                       tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`} />
                <Tooltip
                    formatter={(v) => [`₹${Number(v).toLocaleString("en-IN")}`, "Equity"]}
                    labelFormatter={(idx) => `Day ${idx + 1}`}
                />
                <ReferenceLine y={capital} stroke="#94A3B8" strokeDasharray="3 3" />
                {type === "line" ? (
                    <Line type="monotone" dataKey="equity" stroke="#4B8BF5" strokeWidth={2} dot={false} />
                ) : (
                    <Area type="monotone" dataKey="equity" stroke="#4B8BF5" strokeWidth={2} fill="url(#eqGrad)" />
                )}
            </ChartType>
        </ResponsiveContainer>
    );
}

export default EquityChart;
