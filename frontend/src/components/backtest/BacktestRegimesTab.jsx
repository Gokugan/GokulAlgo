import React, { useMemo } from "react";
import { pnlColor, signedINR } from "../../lib/format";

const WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"];

function WeekdayHourHeatmap({ data }) {
    const { matrix, colorFor } = useMemo(() => {
        const m = {};
        let mn = 0, mx = 0;
        for (const d of data) {
            m[`${d.weekday}_${d.hour}`] = d;
            mn = Math.min(mn, d.avg_pnl);
            mx = Math.max(mx, d.avg_pnl);
        }
        const fn = (v) => {
            if (!v && v !== 0) return "transparent";
            if (v > 0) {
                const t = Math.min(1, v / (mx || 1));
                return `rgba(0, 192, 127, ${0.15 + t * 0.7})`;
            }
            if (v < 0) {
                const t = Math.min(1, v / (mn || -1));
                return `rgba(232, 91, 91, ${0.15 + t * 0.7})`;
            }
            return "rgba(148,163,184,0.1)";
        };
        return { matrix: m, colorFor: fn };
    }, [data]);

    const hours = Array.from({ length: 7 }, (_, i) => 9 + i);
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

export default function BacktestRegimesTab({ result }) {
    const regimeRows = useMemo(
        () => Object.entries(result.regime_breakdown || {}),
        [result.regime_breakdown],
    );
    return (
        <div className="space-y-4">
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
                        {regimeRows.map(([k, v]) => (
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
            <div className="metric-card">
                <div className="uppercase-label mb-3">Weekday × Hour avg P&amp;L</div>
                <WeekdayHourHeatmap data={result.weekday_hour_heatmap || []} />
            </div>
        </div>
    );
}
