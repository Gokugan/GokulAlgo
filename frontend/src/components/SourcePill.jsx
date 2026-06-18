import React from "react";

/**
 * Visual tag indicating where a price/data series came from.
 * Critical for traders to know whether they're looking at LIVE data,
 * a CACHED value, a CONFIG-level seed, or worse — a DEFAULT emergency floor.
 * Synthetic = data series generated client-/server-side (not from broker).
 */
const STYLES = {
    LIVE:      { color: "#00C07F", bg: "rgba(0,192,127,0.10)", border: "rgba(0,192,127,0.35)", label: "LIVE", pulse: true },
    CACHE:     { color: "#4B8BF5", bg: "rgba(75,139,245,0.10)", border: "rgba(75,139,245,0.35)", label: "CACHE" },
    SYNTHETIC: { color: "#F5A623", bg: "rgba(245,166,35,0.12)", border: "rgba(245,166,35,0.35)", label: "SYNTHETIC" },
    CONFIG:    { color: "#94A3B8", bg: "rgba(148,163,184,0.10)", border: "rgba(148,163,184,0.30)", label: "CONFIG" },
    DEFAULT:   { color: "#E85B5B", bg: "rgba(232,91,91,0.10)", border: "rgba(232,91,91,0.35)", label: "DEFAULT" },
    UNKNOWN:   { color: "#94A3B8", bg: "rgba(148,163,184,0.10)", border: "rgba(148,163,184,0.30)", label: "—" },
};

export default function SourcePill({ source, compact = false, label }) {
    const s = STYLES[(source || "UNKNOWN").toUpperCase()] || STYLES.UNKNOWN;
    if (compact) {
        return (
            <span
                title={`Data source: ${s.label}`}
                data-testid={`source-dot-${(source || "unknown").toLowerCase()}`}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-sm text-[8px] font-mono font-bold uppercase tracking-widest"
                style={{ background: s.bg, color: s.color, border: `1px solid ${s.border}` }}
            >
                <span
                    className={`w-1.5 h-1.5 rounded-full ${s.pulse ? "animate-pulse-dot" : ""}`}
                    style={{ background: s.color }}
                />
                {s.label}
            </span>
        );
    }
    return (
        <span
            data-testid={`source-pill-${(source || "unknown").toLowerCase()}`}
            className="inline-flex items-center gap-1.5 px-2 py-1 rounded-md text-[10px] font-mono font-bold uppercase tracking-wider"
            style={{ background: s.bg, color: s.color, border: `1px solid ${s.border}` }}
        >
            <span
                className={`w-1.5 h-1.5 rounded-full ${s.pulse ? "animate-pulse-dot" : ""}`}
                style={{ background: s.color }}
            />
            {label ? `${label}: ${s.label}` : s.label}
        </span>
    );
}
