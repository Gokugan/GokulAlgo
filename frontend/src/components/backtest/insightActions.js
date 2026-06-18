import { toast } from "sonner";

const WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"];
const KNOWN_EVENT_FILTERS = new Set([
    "high_vix", "low_vix", "trending", "sideways", "bullish", "bearish",
    "expiry_week", "gap_up", "gap_down",
    "dow_0", "dow_1", "dow_2", "dow_3", "dow_4",
]);
const REGIMES = ["trending", "sideways", "high_vix"];

/**
 * Translate an AI insight action key into a state mutation against the
 * event-filters list / params dict. Returns true if the action was applied.
 */
export function applyInsightAction(key, { setEventFilters, setParam }) {
    if (!key) return false;

    if (key === "vix_high") {
        setEventFilters((arr) => Array.from(new Set([...arr.filter((x) => x !== "low_vix"), "high_vix"])));
        toast.success("Filter applied: High VIX > 18");
        return true;
    }
    if (key === "vix_low") {
        setEventFilters((arr) => Array.from(new Set([...arr.filter((x) => x !== "high_vix"), "low_vix"])));
        toast.success("Filter applied: Low VIX < 13");
        return true;
    }
    if (key === "expiry_only") {
        setEventFilters((arr) => Array.from(new Set([...arr, "expiry_week"])));
        toast.success("Filter applied: Expiry weeks");
        return true;
    }
    if (key.startsWith("skip_weekday_")) {
        const idx = parseInt(key.split("_")[2]);
        const keep = [0, 1, 2, 3, 4].filter((d) => d !== idx).map((d) => `dow_${d}`);
        setEventFilters((arr) => Array.from(new Set([...arr.filter((x) => !x.startsWith("dow_")), ...keep])));
        toast.success(`Filter applied: skip ${WEEKDAY_NAMES[idx]}`);
        return true;
    }
    if (key.startsWith("regime_")) {
        const r = key.replace("regime_", "");
        if (REGIMES.includes(r)) {
            setEventFilters((arr) => Array.from(new Set([
                ...arr.filter((x) => !REGIMES.includes(x)),
                r,
            ])));
            toast.success(`Filter applied: ${r.replace("_", " ")} regime`);
            return true;
        }
    }
    if (key.startsWith("reduce_")) {
        const r = key.replace("reduce_", "");
        if (REGIMES.includes(r)) {
            const others = REGIMES.filter((x) => x !== r);
            setEventFilters((arr) => Array.from(new Set([
                ...arr.filter((x) => !REGIMES.includes(x)),
                ...others,
            ])));
            toast.success(`Reducing exposure to ${r.replace("_", " ")} regime`);
            return true;
        }
    }
    if (key === "volume_2x") {
        setParam("volume_multiplier", 2.0);
        toast.success("Volume multiplier raised to 2.0×");
        return true;
    }
    if (KNOWN_EVENT_FILTERS.has(key)) {
        setEventFilters((arr) => Array.from(new Set([...arr, key])));
        toast.success(`Filter applied: ${key.replace("_", " ")}`);
        return true;
    }
    toast.message("Insight noted — adjust parameters manually");
    return false;
}
