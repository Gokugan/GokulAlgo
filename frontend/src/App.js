import React from "react";
import "./App.css";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { ThemeProvider } from "./context/ThemeContext";
import { AppProvider } from "./context/AppContext";
import { Toaster } from "sonner";

import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Backtest from "./pages/Backtest";
import Config from "./pages/Config";
import Journal from "./pages/Journal";

function App() {
    return (
        <ThemeProvider>
            <AppProvider>
                <BrowserRouter>
                    <Routes>
                        <Route path="/" element={<Layout />}>
                            <Route index element={<Dashboard />} />
                            <Route path="backtest" element={<Backtest />} />
                            <Route path="config" element={<Config />} />
                            <Route path="journal" element={<Journal />} />
                        </Route>
                    </Routes>
                </BrowserRouter>
                <Toaster
                    position="top-right"
                    theme="dark"
                    toastOptions={{
                        style: {
                            background: "hsl(var(--surface))",
                            border: "1px solid hsl(var(--border))",
                            color: "hsl(var(--foreground))",
                            fontFamily: "Inter, sans-serif",
                        },
                    }}
                />
            </AppProvider>
        </ThemeProvider>
    );
}

export default App;
