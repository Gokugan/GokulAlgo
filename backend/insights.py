"""Deterministic AI insight engine + Strategy Health Score.

Generates evidence-backed insights from a completed backtest:
  - conditional win-rate deltas (VIX bucket, weekday, regime, hour)
  - drawdown attribution
  - contribution analysis (% profit from a slice)
  - stability flags
Each insight carries (claim, evidence, sample_size, confidence).
"""
from __future__ import annotations
from typing import List, Dict, Optional
import math
import numpy as np

# Confidence helpers --------------------------------------------------------

def _wr(trades: list) -> float:
    if not trades:
        return 0.0
    return sum(1 for t in trades if (t.get("pnl") or 0) > 0) / len(trades) * 100.0


def _sample_factor(n: int) -> float:
    """Scale 0..1 by sqrt of sample size, saturating at 100 trades."""
    return min(1.0, math.sqrt(n / 100.0))


def _z_test(p1: float, n1: int, p_baseline: float, n_baseline: int) -> float:
    """Two-proportion z-stat; returns abs(z). Larger = more significant."""
    if n1 == 0 or n_baseline == 0:
        return 0.0
    p1 = p1 / 100.0
    p_b = p_baseline / 100.0
    p_pool = (p1 * n1 + p_b * n_baseline) / (n1 + n_baseline)
    se = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n_baseline))
    if se == 0:
        return 0.0
    return abs((p1 - p_b) / se)


def _confidence(claim_strength: float, n: int, z: float) -> int:
    """Combine evidence into 0-100 confidence."""
    base = min(1.0, claim_strength)
    sample = _sample_factor(n)
    sig = min(1.0, z / 3.0)  # z=3 saturates
    return int(round(100 * (0.5 * base + 0.3 * sample + 0.2 * sig)))


# Slicers -------------------------------------------------------------------

def _slice(trades: list, key: str, value) -> list:
    return [t for t in trades if t.get(key) == value]


def _by_vix_bucket(trades: list) -> Dict[str, list]:
    buckets = {"low": [], "mid": [], "high": []}
    for t in trades:
        v = t.get("vix_at_entry") or 14.0
        if v < 13:
            buckets["low"].append(t)
        elif v < 18:
            buckets["mid"].append(t)
        else:
            buckets["high"].append(t)
    return buckets


def _by_weekday(trades: list) -> Dict[int, list]:
    out: Dict[int, list] = {}
    for t in trades:
        d = t.get("weekday")
        if d is None:
            continue
        out.setdefault(d, []).append(t)
    return out


def _by_regime(trades: list) -> Dict[str, list]:
    out: Dict[str, list] = {}
    for t in trades:
        r = t.get("regime") or "unknown"
        out.setdefault(r, []).append(t)
    return out


WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


# Insight generators --------------------------------------------------------

def _insight_vix(trades: list, baseline_wr: float) -> Optional[dict]:
    bk = _by_vix_bucket(trades)
    high = bk["high"]
    low = bk["low"]
    if len(high) < 8 or len(low) < 8:
        return None
    wr_h = _wr(high)
    wr_l = _wr(low)
    delta = wr_h - wr_l
    if abs(delta) < 8:
        return None
    better = "high-VIX (>18)" if delta > 0 else "low-VIX (<13)"
    multiplier = (wr_h / wr_l) if (delta > 0 and wr_l > 0) else (wr_l / wr_h if wr_h > 0 else 0)
    z = _z_test(wr_h, len(high), wr_l, len(low))
    return {
        "id": "vix-regime",
        "severity": "high" if abs(delta) > 15 else "medium",
        "category": "regime",
        "claim": f"Strategy performs {multiplier:.1f}× better during {better} periods.",
        "evidence": f"{len(high)} trades · {wr_h:.0f}% WR in high-VIX vs {wr_l:.0f}% in low-VIX",
        "action": f"Filter to {better} sessions",
        "action_key": "vix_high" if delta > 0 else "vix_low",
        "confidence": _confidence(abs(delta) / 30, len(high) + len(low), z),
    }


def _insight_weekday(trades: list, baseline_wr: float) -> Optional[dict]:
    bw = _by_weekday(trades)
    if not bw:
        return None
    # find weekday with worst WR (clustered losses) and best WR
    rows = []
    for d, ts in bw.items():
        if len(ts) >= 5:
            rows.append((d, _wr(ts), len(ts)))
    if len(rows) < 3:
        return None
    rows.sort(key=lambda r: r[1])
    worst_day, worst_wr, worst_n = rows[0]
    best_day, best_wr, best_n = rows[-1]
    if best_wr - worst_wr < 15:
        return None
    z = _z_test(best_wr, best_n, worst_wr, worst_n)
    return {
        "id": "weekday-cluster",
        "severity": "medium",
        "category": "calendar",
        "claim": f"Losses cluster on {WEEKDAY_NAMES[worst_day]}s — only {worst_wr:.0f}% WR vs {best_wr:.0f}% on {WEEKDAY_NAMES[best_day]}s.",
        "evidence": f"{worst_n} {WEEKDAY_NAMES[worst_day]} trades · {best_n} {WEEKDAY_NAMES[best_day]} trades",
        "action": f"Reduce or skip trading on {WEEKDAY_NAMES[worst_day]}s",
        "action_key": f"skip_weekday_{worst_day}",
        "confidence": _confidence((best_wr - worst_wr) / 50, worst_n + best_n, z),
    }


def _insight_regime(trades: list, baseline_wr: float) -> Optional[dict]:
    br = _by_regime(trades)
    rows = []
    total_pnl = sum(t.get("pnl") or 0 for t in trades)
    for r, ts in br.items():
        if r == "unknown" or len(ts) < 5:
            continue
        pnl = sum(t.get("pnl") or 0 for t in ts)
        rows.append((r, _wr(ts), len(ts), pnl))
    if not rows:
        return None
    rows.sort(key=lambda x: x[3], reverse=True)
    best = rows[0]
    if total_pnl == 0:
        return None
    contribution = best[3] / total_pnl * 100.0
    if abs(contribution) < 35:
        return None
    return {
        "id": "regime-contribution",
        "severity": "high" if abs(contribution) > 50 else "medium",
        "category": "regime",
        "claim": f"{best[0].replace('_',' ').title()} regime contributes {contribution:.0f}% of total profit.",
        "evidence": f"{best[2]} trades · {best[1]:.0f}% WR · ₹{best[3]:,.0f} P&L",
        "action": f"Concentrate sizing in {best[0]} regime",
        "action_key": f"regime_{best[0]}",
        "confidence": _confidence(abs(contribution) / 80, best[2], 2.0),
    }


def _insight_expiry(trades: list) -> Optional[dict]:
    expiry = [t for t in trades if t.get("is_expiry_week")]
    if len(expiry) < 5:
        return None
    pnl_exp = sum(t.get("pnl") or 0 for t in expiry)
    pnl_total = sum(t.get("pnl") or 0 for t in trades)
    if pnl_total <= 0:
        return None
    pct_trades = len(expiry) / len(trades) * 100.0
    pct_profit = pnl_exp / pnl_total * 100.0
    if pct_profit - pct_trades < 12:
        return None
    return {
        "id": "expiry-contribution",
        "severity": "high",
        "category": "calendar",
        "claim": f"Expiry-week sessions contribute {pct_profit:.0f}% of profits with only {pct_trades:.0f}% of trades.",
        "evidence": f"{len(expiry)} expiry-week trades · ₹{pnl_exp:,.0f} P&L of ₹{pnl_total:,.0f}",
        "action": "Prefer expiry-week setups; deprioritize other days",
        "action_key": "expiry_only",
        "confidence": _confidence((pct_profit - pct_trades) / 50, len(expiry), 2.0),
    }


def _insight_drawdown_attribution(trades: list, drawdowns: list) -> Optional[dict]:
    """Attribute the largest drawdown to the dominant regime in that window."""
    if not drawdowns or not trades:
        return None
    worst = drawdowns[0]
    pi, ti = worst["peak_idx"], worst["trough_idx"]
    if ti <= pi:
        return None
    # crude: regimes of trades whose date index sits in [pi,ti]
    in_window = [t for t in trades if pi <= t.get("day_idx", -1) <= ti]
    if len(in_window) < 3:
        return None
    by_r = {}
    for t in in_window:
        by_r[t.get("regime", "unknown")] = by_r.get(t.get("regime", "unknown"), 0) + 1
    dom = max(by_r.items(), key=lambda kv: kv[1])
    return {
        "id": "drawdown-attribution",
        "severity": "medium",
        "category": "risk",
        "claim": f"Largest drawdown of {worst['dd_pct']:.1f}% concentrated in {dom[0].replace('_', ' ')} regime.",
        "evidence": f"{worst['duration']} days · {len(in_window)} trades · {dom[1]} from {dom[0]} regime",
        "action": "Consider lower sizing or pause in this regime",
        "action_key": f"reduce_{dom[0]}",
        "confidence": _confidence(worst["dd_pct"] / 25, len(in_window), 1.0),
    }


def _insight_volume_filter(trades: list) -> Optional[dict]:
    """If trades with strong volume confirmation outperform clearly."""
    strong = [t for t in trades if (t.get("volume_ratio_at_entry") or 0) >= 2.0]
    weak = [t for t in trades if (t.get("volume_ratio_at_entry") or 0) < 1.6]
    if len(strong) < 5 or len(weak) < 5:
        return None
    wr_s = _wr(strong)
    wr_w = _wr(weak)
    delta = wr_s - wr_w
    if delta < 10:
        return None
    z = _z_test(wr_s, len(strong), wr_w, len(weak))
    return {
        "id": "volume-confirmation",
        "severity": "medium",
        "category": "filter",
        "claim": f"Strong volume confirmation (≥2.0×) lifts WR by {delta:.0f} pp.",
        "evidence": f"{len(strong)} strong-vol trades @ {wr_s:.0f}% WR vs {len(weak)} weak @ {wr_w:.0f}%",
        "action": "Raise volume_multiplier from 1.5 to 2.0",
        "action_key": "volume_2x",
        "confidence": _confidence(delta / 30, len(strong) + len(weak), z),
    }


# Public API ----------------------------------------------------------------

def generate_insights(trades: list, drawdowns: list) -> List[dict]:
    if not trades:
        return []
    baseline_wr = _wr(trades)
    candidates = [
        _insight_vix(trades, baseline_wr),
        _insight_weekday(trades, baseline_wr),
        _insight_regime(trades, baseline_wr),
        _insight_expiry(trades),
        _insight_drawdown_attribution(trades, drawdowns),
        _insight_volume_filter(trades),
    ]
    insights = [c for c in candidates if c is not None]
    insights.sort(key=lambda i: i["confidence"], reverse=True)
    return insights


# Strategy Health Score -----------------------------------------------------

def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def health_score(
    *,
    sharpe: float,
    max_dd_pct: float,
    rolling_sharpe_series: List[Dict],
    total_trades: int,
    regime_breakdown: Dict,
) -> Dict:
    # 1. Risk-adjusted return (Sharpe normalised to 2.0)
    risk_adj = _clamp(sharpe / 2.0)
    # 2. Drawdown discipline (1 - dd/30%, floored at 0)
    dd_disc = _clamp(1.0 - max_dd_pct / 30.0)
    # 3. Stability — low variance of rolling Sharpe
    if len(rolling_sharpe_series) >= 5:
        rs = np.array([v["value"] for v in rolling_sharpe_series])
        stability = _clamp(1.0 - rs.std(ddof=1) / 1.5)
    else:
        stability = 0.5
    # 4. Sample robustness — trades/100, capped
    robustness = _clamp(total_trades / 100.0)
    # 5. Regime diversity — small gap between best and worst regime WR
    regime_wrs = [v["win_rate"] for v in regime_breakdown.values() if v.get("trades", 0) >= 3]
    if len(regime_wrs) >= 2:
        diversity = _clamp(1.0 - (max(regime_wrs) - min(regime_wrs)) / 100.0)
    else:
        diversity = 0.5

    sub = {
        "risk_adjusted_return": round(risk_adj * 100),
        "drawdown_discipline": round(dd_disc * 100),
        "stability": round(stability * 100),
        "sample_robustness": round(robustness * 100),
        "regime_diversity": round(diversity * 100),
    }
    overall = (
        0.30 * risk_adj +
        0.20 * dd_disc +
        0.20 * stability +
        0.15 * robustness +
        0.15 * diversity
    ) * 100.0

    # Strengths / weaknesses heuristics
    strengths = []
    weaknesses = []
    recs = []
    if sub["risk_adjusted_return"] >= 70:
        strengths.append(f"Strong risk-adjusted returns (Sharpe {sharpe:.2f})")
    elif sub["risk_adjusted_return"] < 40:
        weaknesses.append(f"Weak risk-adjusted return (Sharpe {sharpe:.2f})")
        recs.append("Tighten entry filters to lift Sharpe — try ADX>22")
    if sub["drawdown_discipline"] >= 75:
        strengths.append(f"Tight drawdown control (max {max_dd_pct:.1f}%)")
    elif sub["drawdown_discipline"] < 50:
        weaknesses.append(f"Drawdown of {max_dd_pct:.1f}% is elevated")
        recs.append("Reduce risk-per-trade from 1.5% to 1.0%")
    if sub["sample_robustness"] >= 70:
        strengths.append(f"Robust sample size ({total_trades} trades)")
    elif sub["sample_robustness"] < 30:
        weaknesses.append(f"Small sample ({total_trades} trades)")
        recs.append("Extend backtest period to 1 year+ for statistical confidence")
    if sub["regime_diversity"] >= 70:
        strengths.append("Performance is consistent across market regimes")
    elif sub["regime_diversity"] < 40:
        weaknesses.append("Highly regime-dependent")
        recs.append("Add regime filter or run separate strategies per regime")
    if sub["stability"] < 50:
        weaknesses.append("Rolling Sharpe is unstable over time")
        recs.append("Walk-forward test to validate parameter robustness")

    grade = "A+" if overall >= 85 else "A" if overall >= 75 else "B" if overall >= 60 else "C" if overall >= 45 else "D"

    return {
        "score": round(overall),
        "grade": grade,
        "subscores": sub,
        "strengths": strengths[:4],
        "weaknesses": weaknesses[:4],
        "recommendations": recs[:4],
    }
