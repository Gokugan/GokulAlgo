import React from "react";
import { Shield, Check, X, Lightbulb } from "lucide-react";

function gradeColor(score) {
    if (score >= 75) return "#00C07F";
    if (score >= 60) return "#4B8BF5";
    if (score >= 45) return "#F5A623";
    return "#E85B5B";
}

function ScoreRing({ score, grade }) {
    const r = 44;
    const c = 2 * Math.PI * r;
    const pct = Math.max(0, Math.min(100, score));
    const offset = c * (1 - pct / 100);
    const col = gradeColor(score);
    return (
        <svg viewBox="0 0 110 110" className="w-[110px] h-[110px]" data-testid="health-ring">
            <circle cx={55} cy={55} r={r} stroke="rgba(148,163,184,0.18)" strokeWidth={7} fill="none" />
            <circle
                cx={55} cy={55} r={r}
                stroke={col} strokeWidth={7} fill="none"
                strokeDasharray={c} strokeDashoffset={offset}
                strokeLinecap="round"
                transform="rotate(-90 55 55)"
                style={{ transition: "stroke-dashoffset 0.6s ease" }}
            />
            <text x="55" y="56" textAnchor="middle" fontSize="26" fontFamily="JetBrains Mono" fontWeight="700" fill="currentColor">{score}</text>
            <text x="55" y="74" textAnchor="middle" fontSize="11" fontFamily="JetBrains Mono" fill={col}>{grade}</text>
        </svg>
    );
}

function SubBar({ label, value }) {
    const col = gradeColor(value);
    return (
        <div className="flex items-center gap-2 py-1">
            <span className="text-[11px] text-muted-foreground w-32 flex-shrink-0">{label}</span>
            <div className="flex-1 h-1 bg-border rounded-full overflow-hidden">
                <div className="h-full" style={{ width: `${value}%`, background: col, transition: "width 0.5s" }} />
            </div>
            <span className="text-[11px] font-mono w-9 text-right">{value}</span>
        </div>
    );
}

export default function HealthScoreCard({ health }) {
    if (!health) return null;
    const { score, grade, subscores, strengths = [], weaknesses = [], recommendations = [] } = health;
    return (
        <div className="metric-card" data-testid="health-score-card">
            <div className="flex items-start justify-between gap-4">
                <div>
                    <div className="flex items-center gap-2 mb-1">
                        <Shield size={14} className="text-brand" />
                        <span className="uppercase-label">Strategy Health</span>
                    </div>
                    <div className="text-[11px] text-muted-foreground leading-snug max-w-[220px]">
                        Synthesised from risk-adjusted return, drawdown discipline, stability, sample size, and regime diversity.
                    </div>
                </div>
                <ScoreRing score={score} grade={grade} />
            </div>

            <div className="mt-4">
                <SubBar label="Risk-adjusted return" value={subscores.risk_adjusted_return} />
                <SubBar label="Drawdown discipline" value={subscores.drawdown_discipline} />
                <SubBar label="Stability" value={subscores.stability} />
                <SubBar label="Sample robustness" value={subscores.sample_robustness} />
                <SubBar label="Regime diversity" value={subscores.regime_diversity} />
            </div>

            <div className="mt-4 grid grid-cols-1 gap-3">
                {strengths.length > 0 && (
                    <div>
                        <div className="uppercase-label mb-1.5 text-profit/80">Strengths</div>
                        <ul className="space-y-1">
                            {strengths.map((s, i) => (
                                <li key={`s-${s}`} className="flex items-start gap-1.5 text-[12px]" data-testid={`health-strength-${i}`}>
                                    <Check size={12} className="text-profit mt-0.5 flex-shrink-0" />
                                    <span>{s}</span>
                                </li>
                            ))}
                        </ul>
                    </div>
                )}
                {weaknesses.length > 0 && (
                    <div>
                        <div className="uppercase-label mb-1.5 text-loss/80">Weaknesses</div>
                        <ul className="space-y-1">
                            {weaknesses.map((w, i) => (
                                <li key={`w-${w}`} className="flex items-start gap-1.5 text-[12px]" data-testid={`health-weakness-${i}`}>
                                    <X size={12} className="text-loss mt-0.5 flex-shrink-0" />
                                    <span>{w}</span>
                                </li>
                            ))}
                        </ul>
                    </div>
                )}
                {recommendations.length > 0 && (
                    <div>
                        <div className="uppercase-label mb-1.5 text-brand/80">Recommendations</div>
                        <ul className="space-y-1">
                            {recommendations.map((r, i) => (
                                <li key={`r-${r}`} className="flex items-start gap-1.5 text-[12px]" data-testid={`health-rec-${i}`}>
                                    <Lightbulb size={12} className="text-brand mt-0.5 flex-shrink-0" />
                                    <span>{r}</span>
                                </li>
                            ))}
                        </ul>
                    </div>
                )}
            </div>
        </div>
    );
}
