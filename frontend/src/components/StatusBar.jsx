import React from "react";
import { useStatus } from "../context/AppContext";
import { fmtNumber } from "../lib/format";
import { Wifi, WifiOff } from "lucide-react";
import SourcePill from "./SourcePill";

export default function StatusBar({ onSwitchInstrument }) {
    const { status, refreshStatus } = useStatus();
    if (!status) {
        return (
            <header className="h-14 px-6 border-b border-border bg-background/85 backdrop-blur-md sticky top-0 z-20 flex items-center">
                <div className="text-sm text-muted-foreground">Loading status…</div>
            </header>
        );
    }
    const {
        active_instrument, vix, nifty_spot, sensex_spot,
        connected, paper_mode, market_open,
    } = status;

    return (
        <header className="h-14 px-6 border-b border-border bg-background/85 backdrop-blur-md sticky top-0 z-20 flex items-center justify-between">
            <div className="flex items-center gap-4">
                <div className="text-[13px] font-heading font-semibold tracking-tight">ORB Strategy Lab</div>
                <div className="flex items-center gap-1 p-0.5 border border-border rounded-md bg-surface">
                    {["NIFTY 50", "SENSEX"].map((name) => {
                        const active = active_instrument === name;
                        return (
                            <button
                                key={name}
                                data-testid={`instrument-toggle-${name.replace(/\s+/g, "-").toLowerCase()}`}
                                onClick={() => !active && onSwitchInstrument(name)}
                                className={`px-3 py-1 text-[11px] font-medium rounded-sm uppercase tracking-wider transition-colors ${
                                    active
                                        ? "bg-brand text-white"
                                        : "text-muted-foreground hover:text-foreground"
                                }`}
                            >
                                {name}
                            </button>
                        );
                    })}
                </div>
            </div>

            <div className="flex items-center gap-3">
                <span
                    data-testid="vix-chip"
                    className={`pill font-mono ${
                        vix > 13 ? "text-profit border-profit/30" : "text-loss border-loss/30"
                    }`}
                >
                    <span className={`dot ${vix > 13 ? "green" : "red"}`} /> VIX {fmtNumber(vix, 2)}
                </span>
                <div className="hidden md:flex items-center gap-3 text-xs">
                    <div data-testid="spot-nifty" className="font-mono flex items-center gap-1">
                        <span className="text-muted-foreground">N</span> {fmtNumber(nifty_spot, 0)}
                        <SourcePill source={status?.spots?.["NIFTY 50"]?.source} compact />
                    </div>
                    <div data-testid="spot-sensex" className="font-mono flex items-center gap-1">
                        <span className="text-muted-foreground">S</span> {fmtNumber(sensex_spot, 0)}
                        <SourcePill source={status?.spots?.["SENSEX"]?.source} compact />
                    </div>
                </div>
                {paper_mode && (
                    <span
                        data-testid="paper-badge"
                        className="pill text-warn border-warn/30 bg-warn/10"
                    >
                        PAPER
                    </span>
                )}
                <span
                    data-testid="market-state"
                    className={`pill ${market_open ? "text-profit border-profit/30" : "text-muted-foreground"}`}
                >
                    {market_open ? "MARKET OPEN" : "MARKET CLOSED"}
                </span>
                <span
                    data-testid="connection-status"
                    className={`flex items-center gap-1.5 text-[11px] font-medium ${
                        connected ? "text-profit" : "text-loss"
                    }`}
                    onClick={() => refreshStatus()}
                >
                    {connected ? <Wifi size={13} /> : <WifiOff size={13} />}
                    {connected ? "Connected" : "Not connected"}
                </span>
            </div>
        </header>
    );
}
