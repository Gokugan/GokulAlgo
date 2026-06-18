import React from "react";
import { Button } from "../ui/button";
import { Label } from "../ui/label";
import { Input } from "../ui/input";
import { Slider } from "../ui/slider";
import {
    Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "../ui/select";
import { Play, Loader2 } from "lucide-react";
import PeriodFilter from "../PeriodFilter";

const INST = {
    "NIFTY 50": { lot: 65, step: 50, exp: "Tuesday", exch: "NFO" },
    "SENSEX": { lot: 20, step: 100, exp: "Thursday", exch: "BFO" },
};

function SliderField({ label, value, min, max, step, onChange, testId }) {
    return (
        <div data-testid={testId}>
            <Label className="uppercase-label">{label}</Label>
            <Slider className="mt-3" value={[value]} min={min} max={max} step={step}
                    onValueChange={(v) => onChange(v[0])} />
        </div>
    );
}

export default function BacktestConfigPanel({
    params, setParam,
    preset, onPreset, fromDate, toDate, onCustomRange,
    eventFilters, onToggleEvent, onClearEvents,
    sessionFilter, onSession, matchedSessions,
    onRun, loading,
}) {
    const inst = INST[params.instrument];
    return (
        <aside className="space-y-4" data-testid="backtest-config-panel">
            <div className="metric-card space-y-4">
                <div>
                    <Label className="uppercase-label">Instrument</Label>
                    <div className="grid grid-cols-2 gap-2 mt-2">
                        {["NIFTY 50", "SENSEX"].map((n) => (
                            <button
                                key={n}
                                data-testid={`bt-inst-${n.replace(/\s+/g, "-").toLowerCase()}`}
                                onClick={() => setParam("instrument", n)}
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
            </div>

            <div className="metric-card">
                <PeriodFilter
                    preset={preset}
                    onPreset={onPreset}
                    fromDate={fromDate}
                    toDate={toDate}
                    onCustomRange={onCustomRange}
                    eventFilters={eventFilters}
                    onToggleEvent={onToggleEvent}
                    onClearEvents={onClearEvents}
                    sessionFilter={sessionFilter}
                    onSession={onSession}
                    matchedSessions={matchedSessions}
                />
            </div>

            <div className="metric-card space-y-4">
                <div className="uppercase-label">Strategy parameters</div>
                <SliderField label={`EMA period: ${params.ema_period}`}
                             value={params.ema_period} min={10} max={50} step={5}
                             onChange={(v) => setParam("ema_period", v)} testId="bt-ema" />
                <SliderField label={`Volume multiplier: ${Number(params.volume_multiplier).toFixed(1)}×`}
                             value={params.volume_multiplier} min={1.0} max={2.5} step={0.1}
                             onChange={(v) => setParam("volume_multiplier", v)} testId="bt-vol" />
                <SliderField label={`ADX min: ${params.adx_min}`}
                             value={params.adx_min} min={0} max={30} step={5}
                             onChange={(v) => setParam("adx_min", v)} testId="bt-adx" />
                <div>
                    <Label className="uppercase-label">VIX min</Label>
                    <Input type="number" value={params.vix_min}
                           onChange={(e) => setParam("vix_min", parseFloat(e.target.value) || 0)}
                           className="mt-1.5" data-testid="bt-vix" />
                </div>
                <SliderField label={`Stop loss: ${params.sl_pct}%`}
                             value={params.sl_pct} min={5} max={25} step={1}
                             onChange={(v) => setParam("sl_pct", v)} testId="bt-sl" />
                <SliderField label={`Target: ${params.tp_pct}%`}
                             value={params.tp_pct} min={10} max={50} step={1}
                             onChange={(v) => setParam("tp_pct", v)} testId="bt-tp" />
                <div>
                    <Label className="uppercase-label">Max trades/day</Label>
                    <Select value={String(params.max_trades_per_day)}
                            onValueChange={(v) => setParam("max_trades_per_day", parseInt(v))}>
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
                           onChange={(e) => setParam("capital", parseFloat(e.target.value) || 0)}
                           className="mt-1.5 font-mono" data-testid="bt-capital" />
                </div>
            </div>

            <Button onClick={onRun} disabled={loading} className="w-full" data-testid="bt-run">
                {loading ? <Loader2 className="animate-spin mr-2" size={14} /> : <Play size={14} className="mr-2" />}
                Run Backtest
            </Button>
        </aside>
    );
}
