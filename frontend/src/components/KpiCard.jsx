import React from "react";
import { Info, ArrowUp, ArrowDown, Minus } from "lucide-react";
import {
    Tooltip, TooltipContent, TooltipProvider, TooltipTrigger,
} from "./ui/tooltip";

/**
 * KpiCard
 * Premium institutional KPI tile with:
 *  - tabular mono value
 *  - delta vs prior run (▲ green / ▼ red)
 *  - 3-zone threshold band visualization
 *  - tooltip explaining the metric
 */
export default function KpiCard({
    label, value, unit = "",
    tooltip,
    accent,           // optional CSS class to color the number
    delta,            // numeric or null; positive = good
    thresholdBand,    // { value: number, zones: [{ max, color, label }] }
    testId,
    size = "md",      // "sm" | "md" | "lg"
}) {
    const valueCls = size === "lg"
        ? "text-3xl"
        : size === "sm" ? "text-base" : "text-2xl";

    return (
        <div className="metric-card flex flex-col" data-testid={testId}>
            <div className="flex items-center gap-1.5">
                <div className="uppercase-label">{label}</div>
                {tooltip && (
                    <TooltipProvider delayDuration={150}>
                        <Tooltip>
                            <TooltipTrigger asChild>
                                <button className="text-muted-foreground hover:text-foreground transition-colors">
                                    <Info size={11} />
                                </button>
                            </TooltipTrigger>
                            <TooltipContent side="top" className="max-w-[260px] text-xs leading-relaxed">
                                {tooltip}
                            </TooltipContent>
                        </Tooltip>
                    </TooltipProvider>
                )}
            </div>
            <div className={`mt-1 font-mono font-semibold tracking-tight truncate ${valueCls} ${accent || ""}`} title={typeof value === "string" ? value : undefined}>
                {value}{unit && <span className="text-sm text-muted-foreground ml-1">{unit}</span>}
            </div>
            {delta !== undefined && delta !== null && (
                <div className="mt-1 flex items-center gap-1 text-[11px] font-mono">
                    {delta > 0 ? (
                        <span className="text-profit flex items-center gap-0.5"><ArrowUp size={10} /> {Math.abs(delta).toFixed(2)}</span>
                    ) : delta < 0 ? (
                        <span className="text-loss flex items-center gap-0.5"><ArrowDown size={10} /> {Math.abs(delta).toFixed(2)}</span>
                    ) : (
                        <span className="text-muted-foreground flex items-center gap-0.5"><Minus size={10} /> 0</span>
                    )}
                    <span className="text-muted-foreground">vs baseline</span>
                </div>
            )}
            {thresholdBand && <ThresholdBand {...thresholdBand} />}
        </div>
    );
}

/**
 * ThresholdBand renders a horizontal scale with zones (e.g. retail|deployable|exceptional)
 * and a marker at `value` mapped into the total domain.
 */
function ThresholdBand({ value, zones, lowerIsBetter = false }) {
    const totalMax = zones[zones.length - 1].max;
    const totalMin = zones[0].min ?? 0;
    const range = totalMax - totalMin;
    const pct = Math.max(0, Math.min(100, ((value - totalMin) / range) * 100));
    return (
        <div className="mt-3">
            <div className="relative h-1.5 rounded-full overflow-hidden flex">
                {zones.map((z, i) => {
                    const zMin = z.min ?? (i === 0 ? totalMin : zones[i - 1].max);
                    const w = ((z.max - zMin) / range) * 100;
                    return <div key={`zone-${z.label}-${z.max}`} style={{ width: `${w}%`, background: z.color }} />;
                })}
                <div
                    className="absolute top-1/2 w-[3px] h-3 -translate-y-1/2 bg-foreground rounded-sm shadow"
                    style={{ left: `calc(${pct}% - 1.5px)` }}
                />
            </div>
            <div className="mt-1 flex justify-between gap-1 text-[8px] uppercase tracking-wider text-muted-foreground font-mono">
                {zones.map((z, i) => (
                    <span
                        key={`zlabel-${z.label}-${z.max}`}
                        className="truncate flex-1 min-w-0"
                        style={{ textAlign: i === 0 ? "left" : i === zones.length - 1 ? "right" : "center" }}
                    >
                        {z.label}
                    </span>
                ))}
            </div>
        </div>
    );
}

// pre-baked threshold bands for common quant metrics
export const BANDS = {
    sharpe: {
        zones: [
            { min: -1, max: 0.5, color: "rgba(232,91,91,0.4)", label: "weak" },
            { max: 1.0, color: "rgba(245,166,35,0.4)", label: "ok" },
            { max: 2.0, color: "rgba(0,192,127,0.45)", label: "deployable" },
            { max: 4.0, color: "rgba(75,139,245,0.55)", label: "exceptional" },
        ],
    },
    sortino: {
        zones: [
            { min: -1, max: 0.8, color: "rgba(232,91,91,0.4)", label: "weak" },
            { max: 1.5, color: "rgba(245,166,35,0.4)", label: "ok" },
            { max: 3.0, color: "rgba(0,192,127,0.45)", label: "good" },
            { max: 6.0, color: "rgba(75,139,245,0.55)", label: "excellent" },
        ],
    },
    calmar: {
        zones: [
            { min: 0, max: 0.5, color: "rgba(232,91,91,0.4)", label: "weak" },
            { max: 1.5, color: "rgba(245,166,35,0.4)", label: "ok" },
            { max: 3.0, color: "rgba(0,192,127,0.45)", label: "good" },
            { max: 6.0, color: "rgba(75,139,245,0.55)", label: "excellent" },
        ],
    },
    profit_factor: {
        zones: [
            { min: 0, max: 1.0, color: "rgba(232,91,91,0.4)", label: "losing" },
            { max: 1.5, color: "rgba(245,166,35,0.4)", label: "marginal" },
            { max: 2.5, color: "rgba(0,192,127,0.45)", label: "solid" },
            { max: 5.0, color: "rgba(75,139,245,0.55)", label: "elite" },
        ],
    },
    drawdown: {
        zones: [
            { min: 0, max: 5, color: "rgba(0,192,127,0.45)", label: "tight" },
            { max: 15, color: "rgba(245,166,35,0.4)", label: "ok" },
            { max: 30, color: "rgba(232,91,91,0.4)", label: "high" },
            { max: 60, color: "rgba(232,91,91,0.7)", label: "severe" },
        ],
    },
    win_rate: {
        zones: [
            { min: 0, max: 40, color: "rgba(232,91,91,0.4)", label: "weak" },
            { max: 55, color: "rgba(245,166,35,0.4)", label: "average" },
            { max: 70, color: "rgba(0,192,127,0.45)", label: "strong" },
            { max: 100, color: "rgba(75,139,245,0.55)", label: "elite" },
        ],
    },
};
