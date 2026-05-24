import React from "react";
import { NavLink } from "react-router-dom";
import { LayoutDashboard, FlaskConical, Settings, BookOpen, Sun, Moon, TrendingUp } from "lucide-react";
import { useTheme } from "../context/ThemeContext";

const links = [
    { to: "/", label: "Dashboard", icon: LayoutDashboard, testId: "nav-dashboard" },
    { to: "/backtest", label: "Backtest", icon: FlaskConical, testId: "nav-backtest" },
    { to: "/config", label: "Config", icon: Settings, testId: "nav-config" },
    { to: "/journal", label: "Journal", icon: BookOpen, testId: "nav-journal" },
];

export default function Sidebar() {
    const { theme, toggle } = useTheme();
    return (
        <aside
            data-testid="sidebar"
            className="w-[220px] fixed top-0 left-0 h-screen bg-surface border-r border-border flex flex-col z-30"
        >
            <div className="h-14 flex items-center gap-2 px-5 border-b border-border">
                <div className="w-7 h-7 rounded-md bg-brand/15 flex items-center justify-center">
                    <TrendingUp size={16} className="text-brand" />
                </div>
                <div>
                    <div className="text-[13px] font-heading font-semibold tracking-tight leading-none">ORB Strategy</div>
                    <div className="text-[9px] uppercase tracking-[0.18em] text-muted-foreground mt-0.5">Lab</div>
                </div>
            </div>
            <nav className="flex-1 py-3">
                {links.map((l) => (
                    <NavLink
                        key={l.to}
                        to={l.to}
                        end={l.to === "/"}
                        data-testid={l.testId}
                        className={({ isActive }) =>
                            `nav-item flex items-center gap-3 px-5 py-2.5 text-[13px] text-muted-foreground ${
                                isActive ? "nav-item-active text-foreground" : ""
                            }`
                        }
                    >
                        <l.icon size={15} />
                        <span>{l.label}</span>
                    </NavLink>
                ))}
            </nav>
            <div className="border-t border-border p-4 flex items-center justify-between">
                <button
                    onClick={toggle}
                    data-testid="theme-toggle"
                    className="flex items-center gap-2 text-xs text-muted-foreground hover:text-foreground transition-colors"
                >
                    {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
                    <span>{theme === "dark" ? "Light mode" : "Dark mode"}</span>
                </button>
                <span className="text-[9px] uppercase tracking-[0.18em] text-muted-foreground font-mono">v1.0</span>
            </div>
        </aside>
    );
}
