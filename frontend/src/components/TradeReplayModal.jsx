import React, { useMemo } from "react";
import {
    Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription,
} from "./ui/dialog";
import {
    ResponsiveContainer, ComposedChart, Bar, Line, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine, Cell,
} from "recharts";
import { Check, X, ChevronLeft, ChevronRight } from "lucide-react";
import SignalBadge from "./SignalBadge";
import { Button } from "./ui/button";
import { fmtINR, fmtNumber, fmtTime, pnlColor, signedINR } from "../lib/format";

const REGIME_LABEL = {
    trending: "Trending",
    sideways: "Sideways",
    high_vix: "High volatility",
};

/**
 * Custom candle renderer for ComposedChart.
 * Uses two stacked bars: a thin wick (high-low) and a thicker body (open-close).
 * Recharts doesn't have native candles; this gives us trading-terminal feel.
 */
function Candle({ x, y, width, height, payload }) {
    const isUp = payload.close >= payload.open;
    const color = isUp ? "#00C07F" : "#E85B5B";
    const cx = x + width / 2;
    // y/height come from the Bar that we mapped to [low, high]
    // We compute body coordinates from data directly via wickTop/wickBottom on payload.
    const { wickTop, wickBottom, bodyTop, bodyBottom, plotMin, plotMax, plotHeight, plotTop } = payload._geom || {};
    if (wickTop === undefined) return null;
    return (
        <g>
            {/* wick */}
            <line x1={cx} x2={cx} y1={wickTop} y2={wickBottom} stroke={color} strokeWidth={1} />
            {/* body */}
            <rect
                x={x + 1}
                y={bodyTop}
                width={Math.max(2, width - 2)}
                height={Math.max(1, bodyBottom - bodyTop)}
                fill={color}
                opacity={isUp ? 0.85 : 1}
            />
        </g>
    );
}

export default function TradeReplayModal({ trade, onClose, onPrev, onNext, hasPrev, hasNext }) {
    const open = !!trade;

    // Pre-compute candle geometry for the custom shape.
    const data = useMemo(() => {
        if (!trade?.replay?.length) return [];
        const arr = trade.replay;
        const allLows = arr.map((c) => c.low);
        const allHighs = arr.map((c) => c.high);
        const plotMin = Math.min(...allLows);
        const plotMax = Math.max(...allHighs);
        return arr.map((c) => ({
            ts: c.ts,
            label: new Date(c.ts).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false }),
            open: c.open, high: c.high, low: c.low, close: c.close,
            volume: c.volume,
            ema20: c.ema20, vwap: c.vwap,
            range: [c.low, c.high],
            // we'll inject geometry via custom shape using yAxis scale at render-time
            _domain: [plotMin, plotMax],
        }));
    }, [trade]);

    if (!trade) return null;

    const entryIdx = data.findIndex((d) => d.ts === trade.entry_ts);
    const exitIdx = data.findIndex((d) => d.ts === trade.exit_ts);

    return (
        <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
            <DialogContent className="!max-w-5xl p-0 overflow-hidden" data-testid="replay-modal">
                <div className="border-b border-border px-6 py-4 flex items-center justify-between bg-surface">
                    <div>
                        <DialogTitle className="font-heading font-semibold tracking-tight flex items-center gap-3">
                            Trade Replay
                            <SignalBadge signal={trade.type} />
                            <span className={`font-mono font-semibold ${pnlColor(trade.pnl)}`}>
                                {signedINR(trade.pnl)} ({trade.pnl_pct > 0 ? "+" : ""}{trade.pnl_pct}%)
                            </span>
                        </DialogTitle>
                        <DialogDescription className="text-[11px] font-mono mt-1">
                            {trade.date} · Strike {trade.strike} · {trade.lots} lots · Hold {trade.hold_minutes}m · Exit: {trade.exit_reason}
                        </DialogDescription>
                    </div>
                    <div className="flex items-center gap-1.5">
                        <Button variant="outline" size="sm" onClick={onPrev} disabled={!hasPrev} data-testid="replay-prev">
                            <ChevronLeft size={14} /> Prev
                        </Button>
                        <Button variant="outline" size="sm" onClick={onNext} disabled={!hasNext} data-testid="replay-next">
                            Next <ChevronRight size={14} />
                        </Button>
                    </div>
                </div>

                <div className="p-6 space-y-5 max-h-[80vh] overflow-y-auto">
                    {/* Candle chart */}
                    <div className="border border-border rounded-md p-3 bg-background">
                        <CandleChart data={data} entryIdx={entryIdx} exitIdx={exitIdx} trade={trade} />
                    </div>

                    {/* Filter checks at entry */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                        <section>
                            <div className="uppercase-label mb-2">Filter checks at entry</div>
                            <div className="border border-border rounded-md">
                                {(trade.filter_checks || []).map((r) => {
                                    const Icon = r.pass ? Check : X;
                                    const color = r.pass ? "text-profit" : "text-loss";
                                    return (
                                        <div key={r.name} className="flex items-center gap-2 px-3 py-1.5 border-b border-border/40 last:border-0">
                                            <Icon size={13} className={color} />
                                            <span className="text-xs">{r.name}</span>
                                        </div>
                                    );
                                })}
                            </div>
                        </section>
                        <section>
                            <div className="uppercase-label mb-2">Market context</div>
                            <div className="border border-border rounded-md text-xs font-mono divide-y divide-border/40">
                                <Row k="Regime" v={<span className="capitalize">{REGIME_LABEL[trade.regime] || trade.regime}</span>} />
                                <Row k="Weekday" v={["Mon", "Tue", "Wed", "Thu", "Fri"][trade.weekday] || "—"} />
                                <Row k="Expiry week" v={trade.is_expiry_week ? "Yes" : "No"} />
                                <Row k="VIX at entry" v={fmtNumber(trade.vix_at_entry, 2)} />
                                <Row k="ADX at entry" v={fmtNumber(trade.adx_at_entry, 1)} />
                                <Row k="Volume ratio" v={`${fmtNumber(trade.volume_ratio_at_entry, 2)}×`} />
                                <Row k="Gap %" v={`${trade.gap_pct > 0 ? "+" : ""}${trade.gap_pct}%`} />
                            </div>
                        </section>
                    </div>

                    {/* Economics */}
                    <section>
                        <div className="uppercase-label mb-2">Trade economics</div>
                        <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                            <Stat k="Entry premium" v={fmtINR(trade.entry_price, true)} />
                            <Stat k="Exit premium" v={fmtINR(trade.exit_price, true)} />
                            <Stat k="Underlying entry" v={fmtNumber(trade.underlying_at_entry, 2)} />
                            <Stat k="Underlying exit" v={fmtNumber(trade.underlying_at_exit, 2)} />
                            <Stat k="MAE" v={`${trade.mae_pct}%`} accent="text-loss" />
                            <Stat k="MFE" v={`${trade.mfe_pct}%`} accent="text-profit" />
                            <Stat k="SL line" v={fmtINR(trade.sl_line, true)} accent="text-loss" />
                            <Stat k="TP line" v={fmtINR(trade.tp_line, true)} accent="text-profit" />
                        </div>
                    </section>
                </div>
            </DialogContent>
        </Dialog>
    );
}

function Row({ k, v }) {
    return (
        <div className="flex items-center justify-between px-3 py-1.5 text-xs">
            <span className="text-muted-foreground">{k}</span>
            <span className="font-mono">{v}</span>
        </div>
    );
}
function Stat({ k, v, accent }) {
    return (
        <div className="border border-border rounded-md p-2.5">
            <div className="uppercase-label">{k}</div>
            <div className={`font-mono font-semibold mt-1 ${accent || ""}`}>{v}</div>
        </div>
    );
}

/**
 * Lightweight candlestick chart drawn entirely with SVG primitives.
 * Avoids the complications of trying to bend Recharts into native candles.
 */
function CandleChart({ data, entryIdx, exitIdx, trade }) {
    const W = 900;
    const H = 320;
    const PAD = { top: 16, right: 60, bottom: 28, left: 8 };
    const plotW = W - PAD.left - PAD.right;
    const plotH = H - PAD.top - PAD.bottom;
    if (!data.length) return <div className="text-sm text-muted-foreground p-6 text-center">No candles available.</div>;
    const lows = data.map((d) => d.low);
    const highs = data.map((d) => d.high);
    let lo = Math.min(...lows);
    let hi = Math.max(...highs);
    // also fit SL/TP if they're outside underlying range (they're option premiums—won't match, skip)
    const padR = (hi - lo) * 0.08 || 1;
    lo -= padR; hi += padR;
    const y = (v) => PAD.top + plotH * (1 - (v - lo) / (hi - lo));
    const cw = plotW / data.length;
    const x = (i) => PAD.left + cw * i;

    const ticks = 5;
    const gridLines = [];
    for (let i = 0; i <= ticks; i++) {
        const v = lo + ((hi - lo) * i) / ticks;
        gridLines.push({ v, py: y(v) });
    }

    return (
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[320px]" data-testid="replay-candle-chart">
            {/* grid + axis */}
            {gridLines.map((g, i) => (
                <g key={i}>
                    <line x1={PAD.left} x2={W - PAD.right} y1={g.py} y2={g.py} stroke="#2E364F" strokeDasharray="2 4" strokeWidth={1} />
                    <text x={W - PAD.right + 6} y={g.py + 3} fontSize="10" fill="#94A3B8" fontFamily="JetBrains Mono">{g.v.toFixed(0)}</text>
                </g>
            ))}
            {/* VWAP line */}
            <polyline
                fill="none"
                stroke="#F5A623"
                strokeWidth={1.3}
                strokeDasharray="4 3"
                points={data.map((d, i) => d.vwap ? `${x(i) + cw / 2},${y(d.vwap)}` : null).filter(Boolean).join(" ")}
            />
            {/* EMA20 line */}
            <polyline
                fill="none"
                stroke="#4B8BF5"
                strokeWidth={1.3}
                points={data.map((d, i) => d.ema20 ? `${x(i) + cw / 2},${y(d.ema20)}` : null).filter(Boolean).join(" ")}
            />
            {/* candles */}
            {data.map((d, i) => {
                const up = d.close >= d.open;
                const color = up ? "#00C07F" : "#E85B5B";
                const cx = x(i) + cw / 2;
                const bodyTop = y(Math.max(d.open, d.close));
                const bodyBot = y(Math.min(d.open, d.close));
                const wickTop = y(d.high);
                const wickBot = y(d.low);
                return (
                    <g key={i}>
                        <line x1={cx} x2={cx} y1={wickTop} y2={wickBot} stroke={color} strokeWidth={1} />
                        <rect
                            x={cx - cw * 0.32}
                            y={bodyTop}
                            width={cw * 0.64}
                            height={Math.max(1, bodyBot - bodyTop)}
                            fill={color}
                            opacity={up ? 0.85 : 1}
                            rx={0.5}
                        />
                    </g>
                );
            })}
            {/* entry / exit markers */}
            {entryIdx >= 0 && (
                <g>
                    <line x1={x(entryIdx) + cw / 2} x2={x(entryIdx) + cw / 2} y1={PAD.top} y2={H - PAD.bottom} stroke="#4B8BF5" strokeWidth={1.5} strokeDasharray="3 3" />
                    <rect x={x(entryIdx) - 18} y={PAD.top} width={56} height={16} fill="#4B8BF5" rx={2} />
                    <text x={x(entryIdx) + 9} y={PAD.top + 11} fontSize="9" fill="#fff" textAnchor="middle" fontFamily="JetBrains Mono">ENTRY</text>
                </g>
            )}
            {exitIdx >= 0 && (
                <g>
                    <line x1={x(exitIdx) + cw / 2} x2={x(exitIdx) + cw / 2} y1={PAD.top} y2={H - PAD.bottom} stroke={trade.pnl >= 0 ? "#00C07F" : "#E85B5B"} strokeWidth={1.5} strokeDasharray="3 3" />
                    <rect x={x(exitIdx) - 14} y={PAD.top} width={50} height={16} fill={trade.pnl >= 0 ? "#00C07F" : "#E85B5B"} rx={2} />
                    <text x={x(exitIdx) + 11} y={PAD.top + 11} fontSize="9" fill="#fff" textAnchor="middle" fontFamily="JetBrains Mono">EXIT</text>
                </g>
            )}
            {/* x-axis labels (every Nth) */}
            {data.map((d, i) => (i % Math.ceil(data.length / 6) === 0) && (
                <text key={i} x={x(i) + cw / 2} y={H - 10} fontSize="9" fill="#94A3B8" textAnchor="middle" fontFamily="JetBrains Mono">{d.label}</text>
            ))}
            {/* legend */}
            <g transform={`translate(${PAD.left + 6},${PAD.top - 4})`}>
                <text fontSize="9" fill="#4B8BF5" fontFamily="JetBrains Mono">— EMA20</text>
                <text x={60} fontSize="9" fill="#F5A623" fontFamily="JetBrains Mono">⋯ VWAP</text>
            </g>
        </svg>
    );
}
