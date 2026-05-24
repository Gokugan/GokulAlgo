// Indian Rupee + percent formatting helpers.
const INR = new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
});

const INR_PRECISE = new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
});

export const fmtINR = (n, precise = false) => {
    if (n === null || n === undefined || isNaN(n)) return "—";
    return precise ? INR_PRECISE.format(n) : INR.format(n);
};

export const fmtNumber = (n, digits = 2) => {
    if (n === null || n === undefined || isNaN(n)) return "—";
    return Number(n).toLocaleString("en-IN", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    });
};

export const fmtPct = (n, digits = 2) => {
    if (n === null || n === undefined || isNaN(n)) return "—";
    const sign = n > 0 ? "+" : "";
    return `${sign}${Number(n).toFixed(digits)}%`;
};

export const signedINR = (n) => {
    if (n === null || n === undefined || isNaN(n)) return "—";
    const sign = n > 0 ? "+" : n < 0 ? "−" : "";
    return `${sign}${INR_PRECISE.format(Math.abs(n))}`;
};

export const pnlColor = (n) => {
    if (n > 0) return "text-profit";
    if (n < 0) return "text-loss";
    return "text-muted-foreground";
};

export const fmtTime = (iso) => {
    if (!iso) return "—";
    try {
        const d = new Date(iso);
        return d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false });
    } catch {
        return iso;
    }
};

export const fmtDateTime = (iso) => {
    if (!iso) return "—";
    try {
        const d = new Date(iso);
        return d.toLocaleString("en-IN", {
            day: "2-digit", month: "short", year: "2-digit",
            hour: "2-digit", minute: "2-digit", hour12: false,
        });
    } catch {
        return iso;
    }
};
