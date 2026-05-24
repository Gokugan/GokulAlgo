import axios from "axios";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
export const API = `${BACKEND_URL}/api`;

const client = axios.create({ baseURL: API, timeout: 30000 });

async function unwrap(promise) {
    try {
        const res = await promise;
        if (res.data && res.data.success === false) {
            throw new Error(res.data.error || "Request failed");
        }
        return res.data?.data ?? res.data;
    } catch (e) {
        const msg = e?.response?.data?.error || e.message || "Network error";
        throw new Error(msg);
    }
}

export const api = {
    health: () => unwrap(client.get("/health")),
    status: () => unwrap(client.get("/status")),
    getConfig: () => unwrap(client.get("/config")),
    saveConfig: (patch) => unwrap(client.post("/config", patch)),
    instruments: () => unwrap(client.get("/instruments")),
    loginUrl: () => unwrap(client.get("/login")),
    login: (payload) => unwrap(client.post("/login", payload)),
    start: () => unwrap(client.post("/start")),
    stop: () => unwrap(client.post("/stop")),
    signal: () => unwrap(client.get("/signal")),
    trades: (params = {}) => unwrap(client.get("/trades", { params })),
    tradesToday: () => unwrap(client.get("/trades/today")),
    statsDaily: (params = {}) => unwrap(client.get("/stats/daily", { params })),
    backtest: (payload) => unwrap(client.post("/backtest", payload)),
};
