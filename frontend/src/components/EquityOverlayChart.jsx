import React, { useMemo, useState } from "react";
import {
    ResponsiveContainer, ComposedChart, Line, Area, XAxis, YAxis,
    CartesianGrid, Tooltip, ReferenceLine, Brush, Legend,
} from "recharts";
import { useTheme } from "../context/ThemeContext";
import { fmtINR } from "../lib/format";

const REGIME_COLOR = {
    trending: "#00C07F",
    sideways: "#94A3B8",
    high_vix: "#F5A623",
};

export default function EquityOverlayChart({
    equity = [],
    drawdown = [],
    benchmark = [],
    regimeRibbon = [],
    capital = 100000,
    height = 360,
    showBenchmark = true,
    showDrawdown = true,
    showRegime = true,
}) {
    const { theme } = useTheme();
    const grid = theme === "dark" ? "#2E364F" : "#E2E8F0";

    const data = useMemo(() => {
        return equity.map((eq, i) => ({
            idx: i,
            equity: eq,
            dd: drawdown[i] ?? 0,
            bench: benchmark[i] ?? null,
            regime: regimeRibbon[i]?.regime || null,
        }));
    }, [equity, drawdown, benchmark, regimeRibbon]);

    if (!data.length) {
        return (
            <div className="h-[300px] flex items-center justify-center text-sm text-muted-foreground border border-dashed border-border rounded-md">
                No equity data — run a backtest first.
            </div>
        );
    }

    return (
        <div className="space-y-2" data-testid="equity-overlay">
            {/* regime ribbon */}
            {showRegime && (
                <div className="flex h-1.5 rounded-sm overflow-hidden border border-border" data-testid="regime-ribbon">
                    {data.map((d, i) => (
                        <div
                            key={i}
                            title={d.regime}
                            style={{
                                flex: 1,
                                background: REGIME_COLOR[d.regime] || "#475569",
                                opacity: 0.85,
                            }}
                        />
                    ))}
                </div>
            )}
            <ResponsiveContainer width="100%" height={height}>
                <ComposedChart data={data} margin={{ top: 12, right: 16, bottom: 28, left: 0 }}>
                    <defs>
                        <linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#4B8BF5" stopOpacity={0.35} />
                            <stop offset="100%" stopColor="#4B8BF5" stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="ddGrad" x1="0" y1="1" x2="0" y2="0">
                            <stop offset="0%" stopColor="#E85B5B" stopOpacity={0.45} />
                            <stop offset="100%" stopColor="#E85B5B" stopOpacity={0} />
                        </linearGradient>
                    </defs>
                    <CartesianGrid stroke={grid} strokeDasharray="2 4" vertical={false} />
                    <XAxis
                        dataKey="idx"
                        tick={{ fontSize: 10, fill: "#94A3B8", fontFamily: "JetBrains Mono" }}
                        axisLine={false} tickLine={false}
                        tickFormatter={(v) => `D${v}`}
                    />
                    <YAxis
                        yAxisId="eq"
                        orientation="left"
                        tick={{ fontSize: 10, fill: "#94A3B8", fontFamily: "JetBrains Mono" }}
                        axisLine={false} tickLine={false}
                        tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`}
                        width={60}
                    />
                    {showDrawdown && (
                        <YAxis
                            yAxisId="dd"
                            orientation="right"
                            tick={{ fontSize: 10, fill: "#E85B5B", fontFamily: "JetBrains Mono" }}
                            axisLine={false} tickLine={false}
                            tickFormatter={(v) => `${v}%`}
                            domain={["dataMin", 0]}
                            width={40}
                        />
                    )}
                    <Tooltip
                        cursor={{ stroke: "#4B8BF5", strokeWidth: 1, strokeDasharray: "3 3" }}
                        content={<CustomTooltip />}
                    />
                    <ReferenceLine yAxisId="eq" y={capital} stroke="#94A3B8" strokeDasharray="3 3" label={{ value: "start", position: "insideTopLeft", fill: "#94A3B8", fontSize: 10 }} />
                    {showBenchmark && (
                        <Line
                            yAxisId="eq"
                            type="monotone"
                            dataKey="bench"
                            stroke="#94A3B8"
                            strokeWidth={1.5}
                            strokeDasharray="4 4"
                            dot={false}
                            name="Benchmark (buy-hold)"
                            connectNulls
                        />
                    )}
                    <Area
                        yAxisId="eq"
                        type="monotone"
                        dataKey="equity"
                        stroke="#4B8BF5"
                        strokeWidth={2}
                        fill="url(#eqGrad)"
                        name="Strategy equity"
                    />
                    {showDrawdown && (
                        <Area
                            yAxisId="dd"
                            type="monotone"
                            dataKey="dd"
                            stroke="#E85B5B"
                            strokeWidth={1}
                            fill="url(#ddGrad)"
                            name="Drawdown %"
                        />
                    )}
                    <Brush
                        dataKey="idx"
                        height={22}
                        stroke="#4B8BF5"
                        fill="hsl(var(--surface))"
                        travellerWidth={8}
                        tickFormatter={(v) => `D${v}`}
                    />
                    <Legend
                        verticalAlign="top"
                        height={24}
                        iconType="line"
                        wrapperStyle={{ fontSize: 11, fontFamily: "Inter", color: "#94A3B8" }}
                    />
                </ComposedChart>
            </ResponsiveContainer>
            {showRegime && (
                <div className="flex items-center gap-3 text-[10px] font-mono text-muted-foreground">
                    <span className="uppercase-label">Regimes</span>
                    {Object.entries(REGIME_COLOR).map(([k, c]) => (
                        <span key={k} className="flex items-center gap-1">
                            <span className="inline-block w-3 h-1.5 rounded-sm" style={{ background: c }} />
                            <span className="capitalize">{k.replace("_", " ")}</span>
                        </span>
                    ))}
                </div>
            )}
        </div>
    );
}

function CustomTooltip({ active, payload, label }) {
    if (!active || !payload || !payload.length) return null;
    const eq = payload.find((p) => p.dataKey === "equity")?.value;
    const dd = payload.find((p) => p.dataKey === "dd")?.value;
    const bench = payload.find((p) => p.dataKey === "bench")?.value;
    const regime = payload[0]?.payload?.regime;
    return (
        <div className="bg-surface border border-border rounded-md p-3 text-xs font-mono space-y-1 shadow-lg">
            <div className="text-muted-foreground">Day {label}</div>
            <div className="text-foreground">Equity: <span className="text-brand">{fmtINR(eq, true)}</span></div>
            {bench != null && <div className="text-muted-foreground">Benchmark: {fmtINR(bench, true)}</div>}
            {dd != null && <div className="text-loss">Drawdown: {dd}%</div>}
            {regime && <div className="text-muted-foreground capitalize">Regime: {regime.replace("_", " ")}</div>}
        </div>
    );
}
