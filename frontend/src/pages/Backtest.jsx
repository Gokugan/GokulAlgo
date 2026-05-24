import React, { useState } from "react";
import { api } from "../lib/api";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { Label } from "../components/ui/label";
import { Input } from "../components/ui/input";
import { Slider } from "../components/ui/slider";
import {
    Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "../components/ui/select";
import {
    ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid,
    PieChart, Pie, Cell, Legend,
} from "recharts";
import EquityChart from "../components/EquityChart";
import MetricCard from "../components/MetricCard";
import TradeTable from "../components/TradeTable";
import { fmtNumber, fmtPct, pnlColor, signedINR } from "../lib/format";
import { Play, Loader2 } from "lucide-react";
import { useTheme } from "../context/ThemeContext";

const INST_CONST = {
    "NIFTY 50": { lot: 65, step: 50, exp: "Tuesday", exch: "NFO" },
    "SENSEX": { lot: 20, step: 100, exp: "Thursday", exch: "BFO" },
};

export default function Backtest() {
    const { theme } = useTheme();
    const [params, setParams] = useState({
        instrument: "NIFTY 50",
        ema_period: 20,
        volume_multiplier: 1.5,
        adx_min: 20,
        vix_min: 13.0,
        sl_pct: 12,
        tp_pct: 20,
        max_trades_per_day: 2,
        capital: 100000,
        period_days: 180,
        regime: "all",
    });
    const [result, setResult] = useState(null);
    const [loading, setLoading] = useState(false);

    const set = (k, v) => setParams((p) => ({ ...p, [k]: v }));
    const inst = INST_CONST[params.instrument];

    const run = async () => {
        setLoading(true);
        try {
            const r = await api.backtest(params);
            setResult(r);
            toast.success(`Backtest done — ${r.total_trades} trades`);
        } catch (e) { toast.error(e.message); }
        finally { setLoading(false); }
    };

    const insights = (() => {
        if (!result) return [];
        const out = [];
        if (result.win_rate >= 55) out.push(`Solid win-rate of ${result.win_rate}% suggests the 6-filter ORB setup edges out random.`);
        else if (result.win_rate < 40) out.push(`Win-rate below 40% (${result.win_rate}%) — consider loosening volume or tightening VIX filter.`);
        if (result.profit_factor >= 1.5) out.push(`Profit factor ${result.profit_factor} is healthy — wins meaningfully outsize losses.`);
        if (result.max_drawdown_pct > 15) out.push(`Drawdown of ${result.max_drawdown_pct}% is elevated; consider lower risk per trade.`);
        if (result.max_consecutive_losses >= 4) out.push(`Up to ${result.max_consecutive_losses} consecutive losses — psychological tolerance required.`);
        if (result.net_return_pct > 0) out.push(`Net return: ${result.net_return_pct}% over ${result.equity_curve.length} days.`);
        const best = Object.entries(result.regime_breakdown || {})
            .sort((a, b) => b[1].win_rate - a[1].win_rate)[0];
        if (best) out.push(`Best regime: ${best[0]} (${best[1].win_rate}% on ${best[1].trades} trades).`);
        return out.slice(0, 5);
    })();

    const monthly = result?.monthly_pnl?.map((m) => ({ ...m, color: m.pnl_pct >= 0 ? "#00C07F" : "#E85B5B" })) || [];
    const grid = theme === "dark" ? "#2E364F" : "#E2E8F0";

    return (
        <div className="space-y-6" data-testid="backtest-page">
            <div>
                <div className="uppercase-label">Strategy lab</div>
                <h1 className="text-2xl font-heading font-semibold tracking-tight mt-1">Backtest engine</h1>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-[300px_1fr] gap-6">
                <aside className="metric-card space-y-5" data-testid="backtest-config-panel">
                    <div>
                        <Label className="uppercase-label">Instrument</Label>
                        <div className="grid grid-cols-2 gap-2 mt-2">
                            {["NIFTY 50", "SENSEX"].map((n) => (
                                <button
                                    key={n}
                                    data-testid={`bt-inst-${n.replace(/\s+/g, "-").toLowerCase()}`}
                                    onClick={() => set("instrument", n)}
                                    className={`p-2 rounded-md border text-[11px] font-mono uppercase tracking-wider transition-colors ${
                                        params.instrument === n
                                            ? "border-brand bg-brand/10 text-brand"
                                            : "border-border hover:border-muted-foreground"
                                    }`}
                                >{n}</button>
                            ))}
                        </div>
                        <div className="mt-2 text-[10px] text-muted-foreground font-mono">
                            Lot {inst.lot} · Step ₹{inst.step} · {inst.exp} · {inst.exch}
                        </div>
                    </div>

                    <SliderField label={`EMA period: ${params.ema_period}`}
                                 value={params.ema_period} min={10} max={50} step={5}
                                 onChange={(v) => set("ema_period", v)} testId="bt-ema" />
                    <SliderField label={`Volume multiplier: ${params.volume_multiplier.toFixed(1)}x`}
                                 value={params.volume_multiplier} min={1.0} max={2.5} step={0.1}
                                 onChange={(v) => set("volume_multiplier", v)} testId="bt-vol" />
                    <SliderField label={`ADX min: ${params.adx_min}`}
                                 value={params.adx_min} min={0} max={30} step={5}
                                 onChange={(v) => set("adx_min", v)} testId="bt-adx" />
                    <div>
                        <Label className="uppercase-label">VIX min</Label>
                        <Input type="number" value={params.vix_min}
                               onChange={(e) => set("vix_min", parseFloat(e.target.value) || 0)}
                               className="mt-1.5" data-testid="bt-vix" />
                    </div>
                    <SliderField label={`Stop loss: ${params.sl_pct}%`}
                                 value={params.sl_pct} min={5} max={25} step={1}
                                 onChange={(v) => set("sl_pct", v)} testId="bt-sl" />
                    <SliderField label={`Target: ${params.tp_pct}%`}
                                 value={params.tp_pct} min={10} max={50} step={1}
                                 onChange={(v) => set("tp_pct", v)} testId="bt-tp" />
                    <div>
                        <Label className="uppercase-label">Max trades/day</Label>
                        <Select value={String(params.max_trades_per_day)}
                                onValueChange={(v) => set("max_trades_per_day", parseInt(v))}>
                            <SelectTrigger className="mt-1.5" data-testid="bt-maxtrades"><SelectValue /></SelectTrigger>
                            <SelectContent>
                                <SelectItem value="1">1</SelectItem>
                                <SelectItem value="2">2</SelectItem>
                                <SelectItem value="3">3</SelectItem>
                            </SelectContent>
                        </Select>
                    </div>
                    <div>
                        <Label className="uppercase-label">Capital (₹)</Label>
                        <Input type="number" value={params.capital}
                               onChange={(e) => set("capital", parseFloat(e.target.value) || 0)}
                               className="mt-1.5 font-mono" data-testid="bt-capital" />
                    </div>
                    <div>
                        <Label className="uppercase-label">Period</Label>
                        <Select value={String(params.period_days)}
                                onValueChange={(v) => set("period_days", parseInt(v))}>
                            <SelectTrigger className="mt-1.5" data-testid="bt-period"><SelectValue /></SelectTrigger>
                            <SelectContent>
                                <SelectItem value="90">3 months</SelectItem>
                                <SelectItem value="180">6 months</SelectItem>
                                <SelectItem value="365">1 year</SelectItem>
                                <SelectItem value="730">2 years</SelectItem>
                            </SelectContent>
                        </Select>
                    </div>
                    <div>
                        <Label className="uppercase-label">Market regime</Label>
                        <Select value={params.regime} onValueChange={(v) => set("regime", v)}>
                            <SelectTrigger className="mt-1.5" data-testid="bt-regime"><SelectValue /></SelectTrigger>
                            <SelectContent>
                                <SelectItem value="all">All</SelectItem>
                                <SelectItem value="trending">Trending only</SelectItem>
                                <SelectItem value="sideways">Sideways only</SelectItem>
                                <SelectItem value="high_vix">High VIX</SelectItem>
                            </SelectContent>
                        </Select>
                    </div>
                    <Button onClick={run} disabled={loading} className="w-full" data-testid="bt-run">
                        {loading ? <Loader2 className="animate-spin mr-2" size={14} /> : <Play size={14} className="mr-2" />}
                        Run Backtest
                    </Button>
                </aside>

                <section className="space-y-4">
                    {!result && (
                        <div className="metric-card text-center py-16">
                            <div className="uppercase-label">Awaiting input</div>
                            <div className="mt-2 text-sm text-muted-foreground">
                                Configure parameters on the left and click "Run Backtest" to simulate the strategy.
                            </div>
                        </div>
                    )}
                    {result && (
                        <>
                            <div className="grid grid-cols-2 md:grid-cols-4 gap-3" data-testid="bt-metrics">
                                <MetricCard label="Total trades" value={result.total_trades} />
                                <MetricCard label="Win rate" value={fmtPct(result.win_rate, 1)} accent={result.win_rate >= 50 ? "text-profit" : "text-loss"} />
                                <MetricCard label="Profit factor" value={fmtNumber(result.profit_factor, 2)} accent={result.profit_factor >= 1.5 ? "text-profit" : "text-loss"} />
                                <MetricCard label="Net return" value={fmtPct(result.net_return_pct, 2)} accent={pnlColor(result.net_return_pct)} />
                                <MetricCard label="Max drawdown" value={fmtPct(-result.max_drawdown_pct, 2)} accent="text-loss" />
                                <MetricCard label="Avg hold" value={`${fmtNumber(result.avg_hold_minutes, 1)} min`} />
                                <MetricCard label="Max consec. losses" value={result.max_consecutive_losses} />
                                <MetricCard label="Expectancy / trade" value={`${result.expectancy_per_trade}%`} accent={pnlColor(result.expectancy_per_trade)} />
                            </div>

                            <div className="metric-card">
                                <div className="flex items-center justify-between mb-3">
                                    <div className="uppercase-label">Equity curve</div>
                                    <div className="text-[11px] font-mono text-muted-foreground">
                                        Final: ₹{Number(result.final_equity).toLocaleString("en-IN")} (RR {result.rr_ratio})
                                    </div>
                                </div>
                                <EquityChart data={result.equity_curve} capital={result.capital} height={280} />
                            </div>

                            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                <div className="metric-card">
                                    <div className="uppercase-label mb-3">Monthly P&amp;L</div>
                                    <ResponsiveContainer width="100%" height={220}>
                                        <BarChart data={monthly} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
                                            <CartesianGrid stroke={grid} strokeDasharray="2 4" vertical={false} />
                                            <XAxis dataKey="month" tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} />
                                            <YAxis tick={{ fontSize: 10, fill: "#94A3B8" }} axisLine={false} tickLine={false} tickFormatter={(v) => `${v}%`} />
                                            <Tooltip formatter={(v) => [`${v}%`, "P&L"]} />
                                            <Bar dataKey="pnl_pct">
                                                {monthly.map((m, i) => <Cell key={i} fill={m.color} />)}
                                            </Bar>
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                                <div className="metric-card">
                                    <div className="uppercase-label mb-3">Wins vs Losses</div>
                                    <ResponsiveContainer width="100%" height={220}>
                                        <PieChart>
                                            <Pie data={[
                                                { name: "Wins", value: result.win_count },
                                                { name: "Losses", value: result.loss_count },
                                            ]} dataKey="value" innerRadius={50} outerRadius={80} paddingAngle={2}>
                                                <Cell fill="#00C07F" />
                                                <Cell fill="#E85B5B" />
                                            </Pie>
                                            <Legend wrapperStyle={{ fontSize: 11 }} />
                                            <Tooltip />
                                        </PieChart>
                                    </ResponsiveContainer>
                                </div>
                            </div>

                            <div className="metric-card">
                                <div className="uppercase-label mb-3">Regime breakdown</div>
                                <table className="w-full text-sm">
                                    <thead><tr><th className="text-left uppercase-label py-1">Regime</th><th className="text-right uppercase-label py-1">Win rate</th><th className="text-right uppercase-label py-1">Trades</th></tr></thead>
                                    <tbody>
                                        {Object.entries(result.regime_breakdown).map(([k, v]) => (
                                            <tr key={k} className="border-t border-border/40">
                                                <td className="py-2 capitalize">{k.replace("_", " ")}</td>
                                                <td className="py-2 text-right font-mono">{v.win_rate}%</td>
                                                <td className="py-2 text-right font-mono">{v.trades}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>

                            <div className="metric-card">
                                <div className="uppercase-label mb-3">Recent trades</div>
                                <table className="w-full text-sm">
                                    <thead>
                                        <tr className="text-left">
                                            <th className="px-3 py-2 uppercase-label">Date</th>
                                            <th className="px-3 py-2 uppercase-label">Type</th>
                                            <th className="px-3 py-2 uppercase-label text-right">Entry</th>
                                            <th className="px-3 py-2 uppercase-label text-right">Exit</th>
                                            <th className="px-3 py-2 uppercase-label text-right">P&amp;L</th>
                                            <th className="px-3 py-2 uppercase-label text-right">Hold</th>
                                            <th className="px-3 py-2 uppercase-label">Outcome</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {result.trade_log.map((t, i) => (
                                            <tr key={i} className={`border-t border-border/50 ${t.pnl > 0 ? "bg-profit/5" : "bg-loss/5"}`}>
                                                <td className="px-3 py-2 font-mono text-xs">{t.date}</td>
                                                <td className="px-3 py-2 font-mono">{t.type}</td>
                                                <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.entry_price, 2)}</td>
                                                <td className="px-3 py-2 text-right font-mono">{fmtNumber(t.exit_price, 2)}</td>
                                                <td className={`px-3 py-2 text-right font-mono ${pnlColor(t.pnl)}`}>{signedINR(t.pnl)}</td>
                                                <td className="px-3 py-2 text-right font-mono">{t.hold_minutes}m</td>
                                                <td className="px-3 py-2 capitalize">{t.outcome}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>

                            {insights.length > 0 && (
                                <div className="metric-card">
                                    <div className="uppercase-label mb-3">Insights</div>
                                    <ul className="space-y-2 text-sm">
                                        {insights.map((s, i) => (
                                            <li key={i} className="flex gap-2">
                                                <span className="text-brand">›</span><span>{s}</span>
                                            </li>
                                        ))}
                                    </ul>
                                </div>
                            )}
                        </>
                    )}
                </section>
            </div>
        </div>
    );
}

function SliderField({ label, value, min, max, step, onChange, testId }) {
    return (
        <div data-testid={testId}>
            <Label className="uppercase-label">{label}</Label>
            <Slider className="mt-3" value={[value]} min={min} max={max} step={step}
                    onValueChange={(v) => onChange(v[0])} />
        </div>
    );
}
