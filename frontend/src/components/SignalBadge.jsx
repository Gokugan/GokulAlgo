import React from "react";

export default function SignalBadge({ signal, size = "md" }) {
    const cfg = {
        CE: { label: "BUY CE", color: "text-profit", bg: "bg-profit/10", border: "border-profit/30" },
        PE: { label: "BUY PE", color: "text-loss", bg: "bg-loss/10", border: "border-loss/30" },
        NONE: { label: "NO SIGNAL", color: "text-muted-foreground", bg: "bg-surface-hover", border: "border-border" },
    };
    const meta = signal === "CE" ? cfg.CE : signal === "PE" ? cfg.PE : cfg.NONE;
    const sizeCls = size === "lg"
        ? "px-5 py-3 text-base"
        : "px-2 py-0.5 text-[10px]";
    return (
        <span
            data-testid={`signal-badge-${signal || "none"}`}
            className={`inline-flex items-center gap-2 font-mono font-bold uppercase tracking-wider rounded-md border ${meta.color} ${meta.bg} ${meta.border} ${sizeCls}`}
        >
            {meta.label}
        </span>
    );
}
