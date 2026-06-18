import React, { useMemo, useState } from "react";
import { useApp } from "../context/AppContext";
import MetricCard from "../components/MetricCard";
import SignalBadge from "../components/SignalBadge";
import TradeTable from "../components/TradeTable";
import EquityChart from "../components/EquityChart";
import { Button } from "../components/ui/button";
import { api } from "../lib/api";
import { toast } from "sonner";
import { Check, X, Play, Square, RefreshCw, AlertCircle } from "lucide-react";
import { fmtNumber, fmtPct, pnlColor, signedINR } from "../lib/format";
import SourcePill from "../components/SourcePill";

function ReasonRow({ r }) {
    const Icon = r.pass ? Check : X;
    const color = r.pass ? "text-profit" : "text-loss";
    return (
        <div className="flex items-center justify-between py-2 border-b border-border/40 last:border-0" data-testid={`reason-${r.name.replace(/\s+/g, "-").toLowerCase()}`}>
            <div className="flex items-center gap-2">
                <Icon size={14} className={color} />
                <span className="text-xs">{r.name}</span>
            </div>
            <span className="text-[11px] text-muted-foreground font-mono">{r.detail}</span>
        </div>
    );
}

export default function Dashboard() {
    const { status, signal, todayTrades, refreshSignal, refreshStatus } = useApp();
    const [loading, setLoading] = useState(false);

    const equityData = useMemo(() => {
        const startEq = 0;
        let cum = startEq;
        const points = [startEq];
        for (const t of [...todayTrades].sort((a, b) => (a.entry_time || "").localeCompare(b.entry_time || ""))) {
            cum += t.pnl || 0;
            points.push(cum);
        }
        return points;
    }, [todayTrades]);

    const wins = todayTrades.filter((t) => (t.pnl || 0) > 0).length;
    const winRate = todayTrades.length ? (wins / todayTrades.length) * 100 : 0;

    const startStrategy = async () => {
        setLoading(true);
        try {
            await api.start();
            toast.success("Strategy started");
            refreshStatus();
        } catch (e) { toast.error(e.message); }
        finally { setLoading(false); }
    };
    const stopStrategy = async () => {
        setLoading(true);
        try {
            await api.stop();
            toast.success("Strategy stopped");
            refreshStatus();
        } catch (e) { toast.error(e.message); }
        finally { setLoading(false); }
    };
    const checkNow = async () => {
        setLoading(true);
        try { await refreshSignal(); toast.success("Signal refreshed"); }
        catch (e) { toast.error(e.message); }
        finally { setLoading(false); }
    };

    return (
        <div className="space-y-6" data-testid="dashboard-page">
            <div className="flex items-center justify-between">
                <div>
                    <div className="uppercase-label">Live trading</div>
                    <h1 className="text-2xl font-heading font-semibold tracking-tight mt-1">
                        Dashboard — {status?.active_instrument || "—"}
                    </h1>
                </div>
                <div className="flex items-center gap-2">
                    {status?.strategy_running ? (
                        <Button onClick={stopStrategy} disabled={loading} variant="destructive" data-testid="stop-strategy-btn">
                            <Square size={14} className="mr-1.5" /> Stop strategy
                        </Button>
                    ) : (
                        <Button onClick={startStrategy} disabled={loading || status?.kill_switch} data-testid="start-strategy-btn">
                            <Play size={14} className="mr-1.5" /> Start strategy
                        </Button>
                    )}
                    <Button variant="outline" onClick={checkNow} disabled={loading} data-testid="check-signal-btn">
                        <RefreshCw size={14} className="mr-1.5" /> Check signal now
                    </Button>
                </div>
            </div>

            {!status?.connected && (
                <div className="flex items-start gap-3 p-4 bg-brand/5 border border-brand/30 rounded-md">
                    <AlertCircle size={16} className="text-brand mt-0.5" />
                    <div className="flex-1">
                        <div className="text-sm font-medium">Not connected to Zerodha</div>
                        <div className="text-xs text-muted-foreground mt-0.5">
                            Configure your Kite Connect credentials in <a href="/config" className="text-brand underline">Settings</a> to enable live data. Paper mode runs on synthetic data meanwhile.
                        </div>
                    </div>
                </div>
            )}

            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <MetricCard
                    testId="metric-pnl"
                    label="Today's P&L"
                    value={signedINR(status?.daily_pnl || 0)}
                    accent={pnlColor(status?.daily_pnl || 0)}
                />
                <MetricCard
                    testId="metric-trades"
                    label="Trades today / max"
                    value={`${status?.trades_today ?? 0} / 2`}
                />
                <MetricCard
                    testId="metric-winrate"
                    label="Win rate today"
                    value={fmtPct(winRate, 1)}
                    accent={winRate >= 50 ? "text-profit" : "text-loss"}
                />
                <MetricCard
                    testId="metric-state"
                    label="Strategy state"
                    value={
                        status?.kill_switch
                            ? "Kill switch"
                            : status?.strategy_running
                                ? "Active"
                                : "Stopped"
                    }
                    accent={
                        status?.kill_switch ? "text-loss" : status?.strategy_running ? "text-profit" : "text-muted-foreground"
                    }
                />
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
                <section className="lg:col-span-3 space-y-4">
                    <div className="metric-card" data-testid="signal-panel">
                        <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
                            <div className="uppercase-label">Current signal</div>
                            <div className="flex items-center gap-2 flex-wrap">
                                <SourcePill source={signal?.source} label="Data" />
                                {signal?.anchor && signal.source !== "LIVE" && (
                                    <SourcePill source={signal.anchor.source} label="Anchor" />
                                )}
                                <div className="text-[11px] text-muted-foreground font-mono">
                                    Spot {fmtNumber(signal?.spot, 2)} · ATM {signal?.atm_strike} · {signal?.expiry}
                                </div>
                            </div>
                        </div>
                        <SignalBadge signal={signal?.signal} size="lg" />
                        {signal?.symbol && (
                            <div className="mt-3 text-[11px] text-muted-foreground font-mono">
                                Symbol: <span className="text-foreground">{signal.symbol}</span>
                            </div>
                        )}
                        <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mt-5">
                            {[
                                { k: "VWAP", v: fmtNumber(signal?.indicators?.vwap, 2) },
                                { k: "EMA20", v: fmtNumber(signal?.indicators?.ema20, 2) },
                                { k: "ADX", v: fmtNumber(signal?.indicators?.adx, 1) },
                                { k: "VIX", v: fmtNumber(signal?.indicators?.vix, 2) },
                                { k: "Vol ratio", v: fmtNumber(signal?.indicators?.volume_ratio, 2) },
                            ].map((ind) => (
                                <div key={ind.k} className="border border-border rounded-md p-2.5">
                                    <div className="uppercase-label">{ind.k}</div>
                                    <div className="text-sm font-mono mt-0.5">{ind.v}</div>
                                </div>
                            ))}
                        </div>
                        <div className="mt-5 pt-4 border-t border-border/60">
                            <div className="uppercase-label mb-1">Filter checks</div>
                            {(signal?.reasons || []).map((r) => <ReasonRow r={r} key={r.name} />)}
                        </div>
                    </div>

                    <div className="metric-card">
                        <div className="flex items-center justify-between mb-3">
                            <div className="uppercase-label">Today's equity</div>
                            <div className="text-[11px] font-mono text-muted-foreground">
                                {todayTrades.length} trade(s) executed
                            </div>
                        </div>
                        <EquityChart data={equityData} capital={0} height={180} type="line" />
                    </div>
                </section>

                <aside className="lg:col-span-2 space-y-4">
                    <div className="metric-card">
                        <div className="uppercase-label mb-3">Today's trades</div>
                        <TradeTable trades={todayTrades} compact showMode={false} />
                    </div>
                </aside>
            </div>
        </div>
    );
}
