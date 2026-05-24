import React from "react";
import { fmtINR, fmtNumber, fmtTime, pnlColor, signedINR } from "../lib/format";
import SignalBadge from "./SignalBadge";

export default function TradeTable({ trades = [], compact = false, showMode = true }) {
    if (!trades || trades.length === 0) {
        return (
            <div className="p-6 text-center text-sm text-muted-foreground border border-dashed border-border rounded-md">
                No trades yet.
            </div>
        );
    }
    return (
        <div className="overflow-x-auto" data-testid="trade-table">
            <table className="w-full text-sm border-collapse">
                <thead>
                    <tr className="text-left">
                        {!compact && <th className="px-3 py-2 uppercase-label">Date</th>}
                        <th className="px-3 py-2 uppercase-label">Time</th>
                        <th className="px-3 py-2 uppercase-label">Symbol</th>
                        <th className="px-3 py-2 uppercase-label">Type</th>
                        <th className="px-3 py-2 uppercase-label text-right">Entry</th>
                        <th className="px-3 py-2 uppercase-label text-right">Exit</th>
                        {!compact && <th className="px-3 py-2 uppercase-label text-right">Qty</th>}
                        <th className="px-3 py-2 uppercase-label text-right">P&amp;L</th>
                        <th className="px-3 py-2 uppercase-label">Reason</th>
                        {showMode && <th className="px-3 py-2 uppercase-label">Mode</th>}
                    </tr>
                </thead>
                <tbody>
                    {trades.map((t, i) => {
                        const pnl = t.pnl || 0;
                        const tint = pnl > 0 ? "bg-profit/5" : pnl < 0 ? "bg-loss/5" : "";
                        return (
                            <tr
                                key={t.id || i}
                                className={`border-t border-border/60 hover:bg-surface-hover transition-colors ${tint}`}
                                data-testid={`trade-row-${i}`}
                            >
                                {!compact && <td className="px-3 py-2 font-mono text-xs">{t.date}</td>}
                                <td className="px-3 py-2 font-mono text-xs">{fmtTime(t.entry_time)}</td>
                                <td className="px-3 py-2 font-mono text-xs truncate max-w-[180px]" title={t.symbol}>{t.symbol}</td>
                                <td className="px-3 py-2"><SignalBadge signal={t.option_type} /></td>
                                <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.entry_price, 2)}</td>
                                <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.exit_price, 2)}</td>
                                {!compact && <td className="px-3 py-2 text-right font-mono">{t.quantity}</td>}
                                <td className={`px-3 py-2 text-right font-mono font-semibold ${pnlColor(pnl)}`}>
                                    {signedINR(pnl)}
                                </td>
                                <td className="px-3 py-2 text-xs">{t.exit_reason || "—"}</td>
                                {showMode && (
                                    <td className="px-3 py-2 text-[10px] uppercase tracking-wider">
                                        {t.paper_trade ? (
                                            <span className="text-warn">paper</span>
                                        ) : (
                                            <span className="text-profit">live</span>
                                        )}
                                    </td>
                                )}
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </div>
    );
}
