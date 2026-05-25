import React, { useState } from "react";
import { Calendar as CalendarIcon, ChevronDown, Filter, X } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "./ui/popover";
import { Calendar } from "./ui/calendar";
import { Button } from "./ui/button";
import { Separator } from "./ui/separator";

const PRESETS = [
    { id: "1w", label: "1W", days: 7 },
    { id: "1m", label: "1M", days: 30 },
    { id: "3m", label: "3M", days: 90 },
    { id: "6m", label: "6M", days: 180 },
    { id: "ytd", label: "YTD", days: "ytd" },
    { id: "1y", label: "1Y", days: 365 },
    { id: "2y", label: "2Y", days: 730 },
    { id: "max", label: "Max", days: 1825 },
];

const EVENT_GROUPS = [
    {
        title: "Market state",
        items: [
            { id: "high_vix", label: "High VIX > 18" },
            { id: "low_vix", label: "Low VIX < 13" },
            { id: "trending", label: "Trending" },
            { id: "sideways", label: "Sideways" },
            { id: "bullish", label: "Bullish gap" },
            { id: "bearish", label: "Bearish gap" },
        ],
    },
    {
        title: "Calendar",
        items: [
            { id: "expiry_week", label: "Expiry weeks" },
            { id: "gap_up", label: "Gap-up days" },
            { id: "gap_down", label: "Gap-down days" },
            { id: "dow_0", label: "Mondays" },
            { id: "dow_1", label: "Tuesdays" },
            { id: "dow_2", label: "Wednesdays" },
            { id: "dow_3", label: "Thursdays" },
            { id: "dow_4", label: "Fridays" },
        ],
    },
];

const SESSIONS = [
    { id: "all", label: "Full window" },
    { id: "morning", label: "Morning 09:30–10:30" },
    { id: "exclude_lunch", label: "Exclude 12:30–13:30" },
    { id: "power_hour", label: "Power 14:00–14:45" },
];

function fmtDate(d) {
    if (!d) return "";
    return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export default function PeriodFilter({
    preset, onPreset,
    fromDate, toDate, onCustomRange,
    eventFilters, onToggleEvent, onClearEvents,
    sessionFilter, onSession,
    matchedSessions,
}) {
    const [openCal, setOpenCal] = useState(false);
    const [openEvents, setOpenEvents] = useState(false);
    const isCustom = !!(fromDate && toDate);

    return (
        <div className="space-y-3" data-testid="period-filter">
            {/* preset chips */}
            <div>
                <div className="uppercase-label mb-2">Period</div>
                <div className="flex flex-wrap gap-1.5">
                    {PRESETS.map((p) => (
                        <button
                            key={p.id}
                            data-testid={`preset-${p.id}`}
                            onClick={() => onPreset(p.id, p.days)}
                            className={`px-2.5 py-1 rounded-md text-[11px] font-mono uppercase tracking-wider border transition-colors ${
                                preset === p.id && !isCustom
                                    ? "border-brand bg-brand/10 text-brand"
                                    : "border-border text-muted-foreground hover:border-muted-foreground hover:text-foreground"
                            }`}
                        >
                            {p.label}
                        </button>
                    ))}
                    <Popover open={openCal} onOpenChange={setOpenCal}>
                        <PopoverTrigger asChild>
                            <button
                                data-testid="preset-custom"
                                className={`px-2.5 py-1 rounded-md text-[11px] font-mono uppercase tracking-wider border flex items-center gap-1 transition-colors ${
                                    isCustom
                                        ? "border-brand bg-brand/10 text-brand"
                                        : "border-border text-muted-foreground hover:border-muted-foreground hover:text-foreground"
                                }`}
                            >
                                <CalendarIcon size={11} />
                                {isCustom ? `${fmtDate(fromDate)} → ${fmtDate(toDate)}` : "Custom"}
                            </button>
                        </PopoverTrigger>
                        <PopoverContent className="w-auto p-0" align="start">
                            <Calendar
                                mode="range"
                                numberOfMonths={2}
                                selected={{ from: fromDate, to: toDate }}
                                onSelect={(range) => {
                                    onCustomRange(range?.from || null, range?.to || null);
                                    if (range?.from && range?.to) setOpenCal(false);
                                }}
                                initialFocus
                            />
                        </PopoverContent>
                    </Popover>
                </div>
            </div>

            {/* event filters */}
            <div>
                <div className="flex items-center justify-between mb-2">
                    <span className="uppercase-label">Event filters</span>
                    {eventFilters.length > 0 && (
                        <button
                            onClick={onClearEvents}
                            data-testid="clear-events"
                            className="text-[10px] text-muted-foreground hover:text-foreground"
                        >
                            Clear all
                        </button>
                    )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                    {eventFilters.map((id) => {
                        const item = EVENT_GROUPS.flatMap((g) => g.items).find((i) => i.id === id);
                        if (!item) return null;
                        return (
                            <span
                                key={id}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-brand/10 border border-brand/30 text-brand text-[11px] font-mono"
                                data-testid={`chip-${id}`}
                            >
                                {item.label}
                                <button onClick={() => onToggleEvent(id)} className="hover:text-loss">
                                    <X size={11} />
                                </button>
                            </span>
                        );
                    })}
                    <Popover open={openEvents} onOpenChange={setOpenEvents}>
                        <PopoverTrigger asChild>
                            <button
                                data-testid="add-event-filter"
                                className="px-2 py-1 rounded-md border border-dashed border-border text-[11px] font-mono text-muted-foreground hover:text-foreground hover:border-muted-foreground flex items-center gap-1"
                            >
                                <Filter size={11} /> Add filter
                                <ChevronDown size={11} />
                            </button>
                        </PopoverTrigger>
                        <PopoverContent className="w-72 p-3 space-y-3" align="start">
                            {EVENT_GROUPS.map((g) => (
                                <div key={g.title}>
                                    <div className="uppercase-label mb-1.5">{g.title}</div>
                                    <div className="grid grid-cols-2 gap-1">
                                        {g.items.map((item) => {
                                            const active = eventFilters.includes(item.id);
                                            return (
                                                <button
                                                    key={item.id}
                                                    data-testid={`evt-${item.id}`}
                                                    onClick={() => onToggleEvent(item.id)}
                                                    className={`text-left text-[11px] font-mono px-2 py-1 rounded-md border transition-colors ${
                                                        active
                                                            ? "border-brand bg-brand/10 text-brand"
                                                            : "border-border text-muted-foreground hover:border-muted-foreground hover:text-foreground"
                                                    }`}
                                                >
                                                    {item.label}
                                                </button>
                                            );
                                        })}
                                    </div>
                                    <Separator className="my-2" />
                                </div>
                            ))}
                        </PopoverContent>
                    </Popover>
                </div>
            </div>

            {/* session */}
            <div>
                <div className="uppercase-label mb-2">Session</div>
                <div className="flex flex-wrap gap-1.5">
                    {SESSIONS.map((s) => (
                        <button
                            key={s.id}
                            data-testid={`session-${s.id}`}
                            onClick={() => onSession(s.id === "all" ? null : s.id)}
                            className={`px-2.5 py-1 rounded-md text-[11px] font-mono border transition-colors ${
                                (sessionFilter || "all") === s.id
                                    ? "border-brand bg-brand/10 text-brand"
                                    : "border-border text-muted-foreground hover:border-muted-foreground hover:text-foreground"
                            }`}
                        >
                            {s.label}
                        </button>
                    ))}
                </div>
            </div>

            {/* sample size info */}
            {matchedSessions !== undefined && (
                <div className="text-[10px] font-mono text-muted-foreground border-t border-border/60 pt-2" data-testid="sample-info">
                    {matchedSessions} eligible session{matchedSessions === 1 ? "" : "s"} matched filters
                </div>
            )}
        </div>
    );
}
