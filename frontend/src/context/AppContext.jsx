import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { toast } from "sonner";

const Ctx = createContext(null);

export function AppProvider({ children }) {
    const [status, setStatus] = useState(null);
    const [config, setConfig] = useState(null);
    const [signal, setSignal] = useState(null);
    const [todayTrades, setTodayTrades] = useState([]);
    const pollRef = useRef({});

    const refreshStatus = useCallback(async () => {
        try {
            const s = await api.status();
            setStatus(s);
        } catch (e) {
            console.error("[AppContext] status poll failed:", e);
            // status bar shows loading state when status is null
        }
    }, []);

    const refreshConfig = useCallback(async () => {
        try {
            const c = await api.getConfig();
            setConfig(c);
        } catch (e) {
            console.error("[AppContext] config load failed:", e);
            toast.error(`Config load failed: ${e.message}`);
        }
    }, []);

    const refreshSignal = useCallback(async () => {
        try {
            const s = await api.signal();
            setSignal(s);
        } catch (e) {
            console.error("[AppContext] signal poll failed:", e);
        }
    }, []);

    const refreshTodayTrades = useCallback(async () => {
        try {
            const t = await api.tradesToday();
            setTodayTrades(t || []);
        } catch (e) {
            console.error("[AppContext] today's trades poll failed:", e);
        }
    }, []);

    useEffect(() => {
        refreshStatus();
        refreshConfig();
        refreshSignal();
        refreshTodayTrades();
        const sid = setInterval(refreshStatus, 30000);
        const gid = setInterval(refreshSignal, 60000);
        const tid = setInterval(refreshTodayTrades, 30000);
        pollRef.current = { sid, gid, tid };
        return () => {
            clearInterval(sid);
            clearInterval(gid);
            clearInterval(tid);
        };
    }, [refreshStatus, refreshConfig, refreshSignal, refreshTodayTrades]);

    const value = {
        status, config, signal, todayTrades,
        refreshStatus, refreshConfig, refreshSignal, refreshTodayTrades,
        setConfig,
    };

    return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useApp = () => useContext(Ctx);
export const useStatus = () => useContext(Ctx);
