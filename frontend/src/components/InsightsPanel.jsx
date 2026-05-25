import React from "react";
import { Sparkles, TrendingUp, AlertCircle, Calendar, Activity, Filter } from "lucide-react";

const CATEGORY_ICON = {
    regime: Activity,
    calendar: Calendar,
    risk: AlertCircle,
    filter: Filter,
    default: TrendingUp,
};
const SEVERITY = {
    high: { dot: "#00C07F", label: "HIGH CONFIDENCE" },
    medium: { dot: "#F5A623", label: "MEDIUM CONFIDENCE" },
    low: { dot: "#94A3B8", label: "LOW CONFIDENCE" },
};

export default function InsightsPanel({ insights = [], onApplyAction }) {
    if (!insights.length) {
        return (
            <div className="metric-card text-sm text-muted-foreground" data-testid="insights-empty">
                <div className="flex items-center gap-2 mb-2">
                    <Sparkles size={14} className="text-brand" />
                    <span className="uppercase-label">AI Insights</span>
                </div>
                No statistically significant patterns detected yet. Run a longer backtest or relax filters to surface signals.
            </div>
        );
    }
    return (
        <div className="metric-card" data-testid="insights-panel">
            <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                    <Sparkles size={14} className="text-brand" />
                    <span className="uppercase-label">AI Insights</span>
                </div>
                <span className="text-[10px] font-mono text-muted-foreground">{insights.length} finding{insights.length === 1 ? "" : "s"}</span>
            </div>
            <div className="divide-y divide-border/60">
                {insights.map((i) => {
                    const Icon = CATEGORY_ICON[i.category] || CATEGORY_ICON.default;
                    const sev = SEVERITY[i.severity] || SEVERITY.low;
                    return (
                        <div key={i.id} className="py-3" data-testid={`insight-${i.id}`}>
                            <div className="flex items-center gap-2 mb-1">
                                <span className="inline-block w-1.5 h-1.5 rounded-full" style={{ background: sev.dot }} />
                                <span className="text-[9px] font-mono uppercase tracking-widest" style={{ color: sev.dot }}>{sev.label}</span>
                                <Icon size={11} className="text-muted-foreground ml-auto" />
                            </div>
                            <div className="text-sm leading-snug">{i.claim}</div>
                            <div className="mt-1 text-[11px] text-muted-foreground font-mono">{i.evidence}</div>
                            {/* confidence bar */}
                            <div className="mt-2 flex items-center gap-2">
                                <div className="flex-1 h-1 rounded-full bg-border overflow-hidden">
                                    <div className="h-full bg-brand" style={{ width: `${i.confidence}%` }} />
                                </div>
                                <span className="text-[10px] font-mono text-muted-foreground w-9 text-right">{i.confidence}%</span>
                            </div>
                            {i.action && onApplyAction && (
                                <button
                                    onClick={() => onApplyAction(i.action_key)}
                                    data-testid={`insight-action-${i.id}`}
                                    className="mt-2 text-[11px] text-brand hover:underline font-medium"
                                >
                                    → {i.action}
                                </button>
                            )}
                        </div>
                    );
                })}
            </div>
        </div>
    );
}
