import React from "react";
import { MousePointerClick } from "lucide-react";
import { fmtNumber, pnlColor, signedINR } from "../../lib/format";

export default function BacktestTradesTab({ result, onOpenTrade }) {
    const rows = result.trade_log_full || [];
    return (
        <div className="space-y-4">
            <div className="metric-card">
                <div className="flex items-center justify-between mb-3">
                    <div className="uppercase-label">Trade log ({rows.length})</div>
                    <div className="text-[10px] text-muted-foreground flex items-center gap-1">
                        <MousePointerClick size={11} /> click any row to replay
                    </div>
                </div>
                <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                        <thead>
                            <tr className="text-left">
                                <th className="px-3 py-2 uppercase-label">#</th>
                                <th className="px-3 py-2 uppercase-label">Date</th>
                                <th className="px-3 py-2 uppercase-label">Entry</th>
                                <th className="px-3 py-2 uppercase-label">Exit</th>
                                <th className="px-3 py-2 uppercase-label">Type</th>
                                <th className="px-3 py-2 uppercase-label text-right">Entry ₹</th>
                                <th className="px-3 py-2 uppercase-label text-right">Exit ₹</th>
                                <th className="px-3 py-2 uppercase-label text-right">P&amp;L</th>
                                <th className="px-3 py-2 uppercase-label text-right">MAE</th>
                                <th className="px-3 py-2 uppercase-label text-right">MFE</th>
                                <th className="px-3 py-2 uppercase-label">Reason</th>
                            </tr>
                        </thead>
                        <tbody>
                            {rows.map((t, i) => (
                                <tr key={`${t.date}-${t.entry_ts}-${i}`}
                                    data-testid={`bt-trade-row-${i}`}
                                    onClick={() => onOpenTrade(i)}
                                    className="border-t border-border/40 cursor-pointer hover:bg-surface-hover transition-colors">
                                    <td className="px-3 py-2 font-mono text-[10px] text-muted-foreground">{i + 1}</td>
                                    <td className="px-3 py-2 font-mono text-xs">{t.date}</td>
                                    <td className="px-3 py-2 font-mono text-xs">{t.entry_time_str}</td>
                                    <td className="px-3 py-2 font-mono text-xs">{t.exit_time_str}</td>
                                    <td className={`px-3 py-2 font-mono text-xs font-semibold ${t.type === "CE" ? "text-profit" : "text-loss"}`}>{t.type}</td>
                                    <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.entry_price, 2)}</td>
                                    <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.exit_price, 2)}</td>
                                    <td className={`px-3 py-2 text-right font-mono font-semibold ${pnlColor(t.pnl)}`}>{signedINR(t.pnl)}</td>
                                    <td className="px-3 py-2 text-right font-mono text-loss/80 text-xs">{t.mae_pct}%</td>
                                    <td className="px-3 py-2 text-right font-mono text-profit/80 text-xs">{t.mfe_pct}%</td>
                                    <td className="px-3 py-2 text-xs">{t.exit_reason}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
    );
}
