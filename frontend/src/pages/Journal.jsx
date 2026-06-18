import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import {
    Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "../components/ui/select";
import TradeTable from "../components/TradeTable";
import MetricCard from "../components/MetricCard";
import { fmtINR, fmtNumber, fmtPct, pnlColor, signedINR } from "../lib/format";
import { Download, Filter } from "lucide-react";
import {
    ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, Cell, ScatterChart, Scatter,
} from "recharts";
import { useTheme } from "../context/ThemeContext";
import { toast } from "sonner";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];

export default function Journal() {
    const { theme } = useTheme();
    const [trades, setTrades] = useState([]);
    const [instrument, setInstrument] = useState("All");
    const [from, setFrom] = useState(() => {
        const d = new Date();
        d.setDate(d.getDate() - 30);
        return d.toISOString().slice(0, 10);
    });
    const [to, setTo] = useState(() => new Date().toISOString().slice(0, 10));
    const [loading, setLoading] = useState(false);

    const load = useCallback(async () => {
        setLoading(true);
        try {
            const params = { limit: 1000 };
            if (instrument !== "All") params.instrument = instrument;
            const all = await api.trades(params);
            const filtered = (all || []).filter((t) => {
                if (!t.date) return false;
                return t.date >= from && t.date <= to;
            });
            setTrades(filtered);
        } catch (e) {
            console.error("[Journal] trade load failed:", e);
            toast.error(e.message);
        } finally { setLoading(false); }
    }, [instrument, from, to]);
    useEffect(() => { load(); }, [load]);

    const summary = useMemo(() => {
        const total = trades.length;
        const wins = trades.filter((t) => (t.pnl || 0) > 0);
        const losses = trades.filter((t) => (t.pnl || 0) <= 0);
        const totalPnl = trades.reduce((a, t) => a + (t.pnl || 0), 0);
        const best = trades.reduce((m, t) => (t.pnl > (m?.pnl ?? -Infinity) ? t : m), null);
        const worst = trades.reduce((m, t) => (t.pnl < (m?.pnl ?? Infinity) ? t : m), null);
        const holds = trades.map((t) => holdMinutes(t)).filter((x) => x > 0);
        const avgHold = holds.length ? holds.reduce((a, b) => a + b, 0) / holds.length : 0;
        return {
            total, totalPnl,
            winRate: total ? (wins.length / total) * 100 : 0,
            best: best?.pnl || 0,
            worst: worst?.pnl || 0,
            avgHold,
        };
    }, [trades]);

    const byWeekday = useMemo(() => {
        const buckets = WEEKDAYS.map((d) => ({ day: d, pnl: 0, count: 0 }));
        for (const t of trades) {
            const d = new Date(t.date + "T00:00:00");
            const idx = (d.getDay() + 6) % 7; // Mon=0
            if (idx >= 0 && idx <= 4) {
                buckets[idx].pnl += t.pnl || 0;
                buckets[idx].count += 1;
            }
        }
        return buckets;
    }, [trades]);

    const scatter = useMemo(() => {
        return trades.map((t) => {
            const d = new Date(t.entry_time);
            return { hour: d.getHours() + d.getMinutes() / 60, pnl: t.pnl, type: t.option_type };
        }).filter((p) => !isNaN(p.hour));
    }, [trades]);

    const exportCsv = () => {
        if (!trades.length) { toast.message("No trades to export"); return; }
        const headers = ["date", "entry_time", "exit_time", "instrument", "symbol", "option_type", "strike", "entry_price", "exit_price", "quantity", "pnl", "exit_reason", "paper_trade"];
        const lines = [headers.join(",")];
        for (const t of trades) {
            lines.push(headers.map((h) => JSON.stringify(t[h] ?? "")).join(","));
        }
        const blob = new Blob([lines.join("\n")], { type: "text/csv" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url; a.download = `orb_trades_${from}_${to}.csv`; a.click();
        URL.revokeObjectURL(url);
    };

    const grid = theme === "dark" ? "#2E364F" : "#E2E8F0";

    return (
        <div className="space-y-6" data-testid="journal-page">
            <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
                <div>
                    <div className="uppercase-label">History</div>
                    <h1 className="text-2xl font-heading font-semibold tracking-tight mt-1">Trade journal</h1>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                    <div className="flex items-center gap-2">
                        <Filter size={14} className="text-muted-foreground" />
                        <Label className="uppercase-label">From</Label>
                        <Input data-testid="j-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} className="w-[140px]" />
                        <Label className="uppercase-label">To</Label>
                        <Input data-testid="j-to" type="date" value={to} onChange={(e) => setTo(e.target.value)} className="w-[140px]" />
                    </div>
                    <Select value={instrument} onValueChange={setInstrument}>
                        <SelectTrigger data-testid="j-instrument" className="w-[140px]"><SelectValue /></SelectTrigger>
                        <SelectContent>
                            <SelectItem value="All">All</SelectItem>
                            <SelectItem value="NIFTY 50">NIFTY 50</SelectItem>
                            <SelectItem value="SENSEX">SENSEX</SelectItem>
                        </SelectContent>
                    </Select>
                    <Button variant="outline" onClick={exportCsv} data-testid="j-export"><Download size={14} className="mr-1.5" /> Export CSV</Button>
                </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
                <MetricCard label="Total trades" value={summary.total} testId="j-metric-total" />
                <MetricCard label="Total P&L" value={signedINR(summary.totalPnl)} accent={pnlColor(summary.totalPnl)} testId="j-metric-pnl" />
                <MetricCard label="Win rate" value={fmtPct(summary.winRate, 1)} accent={summary.winRate >= 50 ? "text-profit" : "text-loss"} />
                <MetricCard label="Best trade" value={signedINR(summary.best)} accent="text-profit" />
                <MetricCard label="Worst trade" value={signedINR(summary.worst)} accent="text-loss" />
                <MetricCard label="Avg hold" value={`${fmtNumber(summary.avgHold, 1)} min`} />
            </div>

            <div className="metric-card">
                <div className="uppercase-label mb-3">All trades ({trades.length})</div>
                <TradeTable trades={trades} />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="metric-card">
                    <div className="uppercase-label mb-3">P&amp;L by weekday</div>
                    <ResponsiveContainer width="100%" height={240}>
                        <BarChart data={byWeekday}>
                            <CartesianGrid stroke={grid} strokeDasharray="2 4" vertical={false} />
                            <XAxis dataKey="day" tick={{ fontSize: 11, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                            <YAxis tick={{ fontSize: 11, fill: "#94A3B8" }} axisLine={false} tickLine={false} tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`} />
                            <Tooltip formatter={(v) => [fmtINR(v, true), "P&L"]} />
                            <Bar dataKey="pnl">
                                {byWeekday.map((b) => <Cell key={b.day} fill={b.pnl >= 0 ? "#00C07F" : "#E85B5B"} />)}
                            </Bar>
                        </BarChart>
                    </ResponsiveContainer>
                </div>
                <div className="metric-card">
                    <div className="uppercase-label mb-3">P&amp;L by entry hour</div>
                    <ResponsiveContainer width="100%" height={240}>
                        <ScatterChart>
                            <CartesianGrid stroke={grid} strokeDasharray="2 4" />
                            <XAxis type="number" dataKey="hour" domain={[9, 16]} tickCount={8} tick={{ fontSize: 11, fill: "#94A3B8" }} tickFormatter={(v) => `${Math.floor(v)}:00`} />
                            <YAxis type="number" dataKey="pnl" tick={{ fontSize: 11, fill: "#94A3B8" }} tickFormatter={(v) => `₹${(v / 1000).toFixed(0)}k`} />
                            <Tooltip formatter={(v, n) => n === "pnl" ? [fmtINR(v, true), "P&L"] : [v, n]} />
                            <Scatter data={scatter.filter((p) => p.type === "CE")} fill="#00C07F" name="CE" />
                            <Scatter data={scatter.filter((p) => p.type === "PE")} fill="#E85B5B" name="PE" />
                        </ScatterChart>
                    </ResponsiveContainer>
                </div>
            </div>
        </div>
    );
}

function holdMinutes(t) {
    if (!t.entry_time || !t.exit_time) return 0;
    const a = new Date(t.entry_time).getTime();
    const b = new Date(t.exit_time).getTime();
    return Math.max(0, (b - a) / 60000);
}
