import React from "react";

export default function MetricCard({ label, value, delta, accent, hint, mono = true, testId }) {
    const accentClass = accent || "";
    return (
        <div className="metric-card" data-testid={testId}>
            <div className="uppercase-label">{label}</div>
            <div className={`mt-1 text-2xl font-mono font-semibold tracking-tight ${accentClass}`}>
                {value}
            </div>
            {hint && <div className="mt-1 text-[11px] text-muted-foreground">{hint}</div>}
            {delta && (
                <div className="mt-1 text-[11px] font-mono">{delta}</div>
            )}
        </div>
    );
}
