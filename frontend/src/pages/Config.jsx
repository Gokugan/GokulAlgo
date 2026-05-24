import React, { useEffect, useState } from "react";
import { useApp } from "../context/AppContext";
import { api } from "../lib/api";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Switch } from "../components/ui/switch";
import { Slider } from "../components/ui/slider";
import { ExternalLink, Save, KeyRound, Check, X } from "lucide-react";
import { fmtINR } from "../lib/format";

const INST = {
    "NIFTY 50": { exch: "NFO", lot: 65, step: 50, exp: "Tuesday" },
    "SENSEX": { exch: "BFO", lot: 20, step: 100, exp: "Thursday" },
};

export default function Config() {
    const { config, status, refreshConfig, refreshStatus } = useApp();
    const [form, setForm] = useState(null);
    const [reqToken, setReqToken] = useState("");
    const [loading, setLoading] = useState(false);

    useEffect(() => {
        if (config) setForm({ ...config });
    }, [config]);

    if (!form) return <div className="text-sm text-muted-foreground">Loading…</div>;
    const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
    const inst = INST[form.active_instrument];

    const save = async () => {
        setLoading(true);
        try {
            const patch = { ...form };
            if (patch.kite_api_secret === "•••••") delete patch.kite_api_secret;
            await api.saveConfig(patch);
            toast.success("Configuration saved");
            await refreshConfig();
            await refreshStatus();
        } catch (e) { toast.error(e.message); }
        finally { setLoading(false); }
    };

    const openLogin = async () => {
        try {
            // first ensure api key is saved
            if (form.kite_api_key) {
                await api.saveConfig({ kite_api_key: form.kite_api_key, kite_api_secret: form.kite_api_secret === "•••••" ? undefined : form.kite_api_secret });
            }
            const { login_url } = await api.loginUrl();
            window.open(login_url, "_blank", "noopener");
        } catch (e) { toast.error(e.message); }
    };

    const generateToken = async () => {
        if (!reqToken.trim()) { toast.error("Paste request_token first"); return; }
        setLoading(true);
        try {
            await api.login({
                request_token: reqToken.trim(),
                api_key: form.kite_api_key || undefined,
                api_secret: form.kite_api_secret && form.kite_api_secret !== "•••••" ? form.kite_api_secret : undefined,
            });
            toast.success("Access token generated");
            setReqToken("");
            await refreshStatus();
        } catch (e) { toast.error(e.message); }
        finally { setLoading(false); }
    };

    const maxLossPerTrade = form.capital * (form.risk_per_trade_pct / 100);
    const maxDailyLoss = form.capital * (form.daily_loss_limit_pct / 100);

    return (
        <div className="space-y-6 max-w-4xl" data-testid="config-page">
            <div>
                <div className="uppercase-label">Settings</div>
                <h1 className="text-2xl font-heading font-semibold tracking-tight mt-1">Strategy configuration</h1>
            </div>

            <Section title="Instrument selection">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {Object.entries(INST).map(([name, c]) => {
                        const active = form.active_instrument === name;
                        return (
                            <button
                                key={name}
                                data-testid={`cfg-inst-${name.replace(/\s+/g, "-").toLowerCase()}`}
                                onClick={() => set("active_instrument", name)}
                                className={`text-left p-4 rounded-md border transition-colors ${
                                    active ? "border-brand bg-brand/10" : "border-border hover:border-muted-foreground"
                                }`}
                            >
                                <div className="flex items-center justify-between">
                                    <span className="font-heading font-semibold">{name}</span>
                                    {active && <Check size={16} className="text-brand" />}
                                </div>
                                <div className="mt-2 text-[11px] text-muted-foreground font-mono">
                                    Exchange {c.exch} · Lot {c.lot} · Strike ₹{c.step} · Expiry {c.exp}
                                </div>
                            </button>
                        );
                    })}
                </div>
                <div className="mt-2 text-[11px] text-warn">
                    Note: switching instrument resets today&apos;s trade count and stops any running strategy.
                </div>
            </Section>

            <Section title="Zerodha connection">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <Field label="API Key">
                        <Input data-testid="cfg-api-key" value={form.kite_api_key || ""}
                               onChange={(e) => set("kite_api_key", e.target.value)}
                               type="text" placeholder="e.g. xxxxxxxxxx" />
                    </Field>
                    <Field label="API Secret">
                        <Input data-testid="cfg-api-secret" value={form.kite_api_secret || ""}
                               onChange={(e) => set("kite_api_secret", e.target.value)}
                               type="password" placeholder="secret" />
                    </Field>
                </div>
                <div className="flex flex-wrap items-center gap-3 mt-3">
                    <Button variant="outline" onClick={openLogin} data-testid="cfg-open-login">
                        <ExternalLink size={14} className="mr-1.5" /> Open Zerodha login
                    </Button>
                    <Input data-testid="cfg-request-token" placeholder="Paste request_token after login"
                           value={reqToken} onChange={(e) => setReqToken(e.target.value)}
                           className="max-w-md" />
                    <Button onClick={generateToken} disabled={loading} data-testid="cfg-gen-token">
                        <KeyRound size={14} className="mr-1.5" /> Generate access token
                    </Button>
                    <span className={`pill text-[11px] ${status?.connected ? "text-profit border-profit/30" : "text-muted-foreground"}`}>
                        <span className={`dot ${status?.connected ? "green" : "red"}`} />
                        {status?.connected ? "Connected" : "Not connected"}
                    </span>
                </div>
            </Section>

            <Section title="Strategy parameters">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <SliderField label={`EMA period: ${form.ema_period}`} testId="cfg-ema"
                                 value={form.ema_period} min={10} max={50} step={5}
                                 onChange={(v) => set("ema_period", v)} />
                    <SliderField label={`Volume multiplier: ${Number(form.volume_multiplier).toFixed(1)}x`} testId="cfg-vol"
                                 value={form.volume_multiplier} min={1.0} max={2.5} step={0.1}
                                 onChange={(v) => set("volume_multiplier", v)} />
                    <SliderField label={`ADX min: ${form.adx_min}`} testId="cfg-adx"
                                 value={form.adx_min} min={0} max={30} step={5}
                                 onChange={(v) => set("adx_min", v)} />
                    <Field label="VIX min">
                        <Input data-testid="cfg-vix" type="number" step="0.1"
                               value={form.vix_min}
                               onChange={(e) => set("vix_min", parseFloat(e.target.value) || 0)} />
                    </Field>
                    <SliderField label={`Stop loss: ${form.sl_pct}%`} testId="cfg-sl"
                                 value={form.sl_pct} min={5} max={25} step={1}
                                 onChange={(v) => set("sl_pct", v)} />
                    <SliderField label={`Target: ${form.tp_pct}%`} testId="cfg-tp"
                                 value={form.tp_pct} min={10} max={50} step={1}
                                 onChange={(v) => set("tp_pct", v)} />
                    <Field label="Entry start (HH:MM)">
                        <Input data-testid="cfg-entry-start" value={form.entry_start}
                               onChange={(e) => set("entry_start", e.target.value)} />
                    </Field>
                    <Field label="Entry end (HH:MM)">
                        <Input data-testid="cfg-entry-end" value={form.entry_end}
                               onChange={(e) => set("entry_end", e.target.value)} />
                    </Field>
                    <Field label="Hard exit (HH:MM)">
                        <Input data-testid="cfg-hard-exit" value={form.hard_exit_time}
                               onChange={(e) => set("hard_exit_time", e.target.value)} />
                    </Field>
                </div>
            </Section>

            <Section title="Risk management">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <Field label="Capital (₹)">
                        <Input data-testid="cfg-capital" type="number" value={form.capital}
                               onChange={(e) => set("capital", parseFloat(e.target.value) || 0)} className="font-mono" />
                    </Field>
                    <SliderField label={`Risk per trade: ${form.risk_per_trade_pct}%`} testId="cfg-risk"
                                 value={form.risk_per_trade_pct} min={0.5} max={5} step={0.1}
                                 onChange={(v) => set("risk_per_trade_pct", Number(v.toFixed(1)))} />
                    <Field label="Max trades / day">
                        <Input data-testid="cfg-maxtrades" type="number" value={form.max_trades_per_day}
                               onChange={(e) => set("max_trades_per_day", parseInt(e.target.value) || 1)} />
                    </Field>
                    <SliderField label={`Daily loss limit: ${form.daily_loss_limit_pct}%`} testId="cfg-dailyloss"
                                 value={form.daily_loss_limit_pct} min={2} max={25} step={1}
                                 onChange={(v) => set("daily_loss_limit_pct", v)} />
                    <Field label="Lot size (read-only)">
                        <Input value={inst.lot} disabled className="font-mono opacity-60" data-testid="cfg-lotsize" />
                    </Field>
                    <Field label="Strike step (read-only)">
                        <Input value={`₹${inst.step}`} disabled className="font-mono opacity-60" />
                    </Field>
                </div>
                <div className="grid grid-cols-2 gap-3 mt-4">
                    <div className="metric-card">
                        <div className="uppercase-label">Max loss per trade</div>
                        <div className="text-lg font-mono font-semibold text-loss mt-1" data-testid="cfg-calc-pertrade">{fmtINR(maxLossPerTrade, true)}</div>
                    </div>
                    <div className="metric-card">
                        <div className="uppercase-label">Max daily loss</div>
                        <div className="text-lg font-mono font-semibold text-loss mt-1" data-testid="cfg-calc-daily">{fmtINR(maxDailyLoss, true)}</div>
                    </div>
                </div>
            </Section>

            <Section title="Paper trade mode">
                <div className="flex items-center justify-between p-4 border border-border rounded-md">
                    <div>
                        <div className="text-sm font-medium">Paper mode</div>
                        <div className="text-[11px] text-muted-foreground">Simulate trades using live market data, no real orders.</div>
                    </div>
                    <Switch data-testid="cfg-paper-toggle" checked={!!form.paper_trade} onCheckedChange={(v) => set("paper_trade", v)} />
                </div>
                {form.paper_trade && (
                    <div className="mt-3 p-3 border border-warn/30 bg-warn/10 text-warn text-[11px] rounded-md uppercase tracking-wider font-mono">
                        Paper mode is ON — no real orders will be placed.
                    </div>
                )}
            </Section>

            <div className="flex justify-end">
                <Button onClick={save} disabled={loading} data-testid="cfg-save">
                    <Save size={14} className="mr-1.5" /> Save configuration
                </Button>
            </div>
        </div>
    );
}

function Section({ title, children }) {
    return (
        <section className="metric-card">
            <h2 className="text-base font-heading font-semibold tracking-tight mb-4">{title}</h2>
            {children}
        </section>
    );
}

function Field({ label, children }) {
    return (
        <div>
            <Label className="uppercase-label">{label}</Label>
            <div className="mt-1.5">{children}</div>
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
