import React, { useState } from "react";
import { Outlet } from "react-router-dom";
import Sidebar from "./Sidebar";
import StatusBar from "./StatusBar";
import Disclaimer from "./Disclaimer";
import { useApp } from "../context/AppContext";
import { api } from "../lib/api";
import { toast } from "sonner";
import {
    Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "./ui/dialog";
import { Button } from "./ui/button";

export default function Layout() {
    const { status, refreshStatus, refreshConfig, refreshSignal } = useApp();
    const [pendingInstrument, setPendingInstrument] = useState(null);

    const switchInstrument = async (name) => {
        // if running, confirm first
        if (status?.strategy_running) {
            setPendingInstrument(name);
            return;
        }
        await doSwitch(name);
    };

    const doSwitch = async (name) => {
        try {
            await api.saveConfig({ active_instrument: name });
            toast.success(`Switched to ${name}`);
            refreshStatus();
            refreshConfig();
            refreshSignal();
        } catch (e) {
            toast.error(e.message);
        }
    };

    return (
        <div className="App min-h-screen bg-background text-foreground">
            <Sidebar />
            <div className="ml-[220px]">
                <StatusBar onSwitchInstrument={switchInstrument} />
                {status?.paper_mode && (
                    <div
                        data-testid="paper-banner"
                        className="bg-warn/10 border-b border-warn/30 text-warn px-6 py-1.5 text-[11px] font-mono uppercase tracking-wider"
                    >
                        Paper mode — no real orders will be placed
                    </div>
                )}
                {status?.kill_switch && (
                    <div
                        data-testid="killswitch-banner"
                        className="bg-loss/10 border-b border-loss/30 text-loss px-6 py-2 text-xs font-mono uppercase tracking-wider"
                    >
                        Kill switch active — daily loss limit reached. Strategy disabled until tomorrow.
                    </div>
                )}
                <main className="max-w-[1280px] mx-auto px-6 py-6">
                    <Outlet />
                    <Disclaimer />
                </main>
            </div>

            <Dialog open={!!pendingInstrument} onOpenChange={(o) => !o && setPendingInstrument(null)}>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle>Switch active instrument?</DialogTitle>
                        <DialogDescription>
                            Strategy is currently running. Switching to <b>{pendingInstrument}</b> will reset
                            today&apos;s trade count, daily P&amp;L, and stop the active strategy.
                        </DialogDescription>
                    </DialogHeader>
                    <DialogFooter>
                        <Button variant="ghost" onClick={() => setPendingInstrument(null)} data-testid="switch-cancel">Cancel</Button>
                        <Button
                            data-testid="switch-confirm"
                            onClick={async () => {
                                const n = pendingInstrument;
                                setPendingInstrument(null);
                                try {
                                    await api.stop();
                                } catch (e) {
                                    console.error("[Layout] strategy stop on instrument switch failed:", e);
                                }
                                await doSwitch(n);
                            }}
                        >
                            Switch &amp; reset
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </div>
    );
}
