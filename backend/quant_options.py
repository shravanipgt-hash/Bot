"""Institutional Options Analytics: Net Gamma Exposure (GEX), Gamma Flip, IV Skew & IV Rank."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

_VIX_HIST_CACHE: tuple[float, Dict[str, float]] = (0.0, {"low": 10.5, "high": 24.5, "cur": 15.0})


def compute_iv_rank(current_vix: float) -> Dict[str, Any]:
    """Compute India VIX 52-week IV Rank (0-100) and strategy regime."""
    global _VIX_HIST_CACHE
    now_ts = time.time()
    cached_ts, stats = _VIX_HIST_CACHE
    if (now_ts - cached_ts) > 1800.0:
        try:
            import yfinance as yf
            hist = yf.Ticker("^INDIAVIX").history(period="1y", interval="1d")
            if hist is not None and not hist.empty and len(hist) >= 20:
                closes = [float(x) for x in hist["Close"].dropna().tolist()]
                stats = {
                    "low": round(min(closes), 2),
                    "high": round(max(closes), 2),
                    "cur": round(closes[-1], 2),
                }
                _VIX_HIST_CACHE = (now_ts, stats)
        except Exception:
            pass

    cur = float(current_vix or stats["cur"] or 15.0)
    lo = min(stats["low"], cur)
    hi = max(stats["high"], cur)
    span = max(hi - lo, 1.0)
    ivr = round(max(0.0, min(100.0, ((cur - lo) / span) * 100.0)), 1)
    regime = "SPREAD_HEDGE" if ivr >= 55.0 else "DIRECTIONAL_BUY"
    return {
        "ivr": ivr,
        "vix_52w_low": lo,
        "vix_52w_high": hi,
        "strategy_regime": regime,
    }


def compute_gex_and_skew(
    rows: List[Dict[str, Any]],
    spot: float,
    lot_size: int,
    india_vix: float,
) -> Dict[str, Any]:
    """Compute per-strike & aggregate Net Gamma Exposure (GEX in ₹ Cr), Gamma Flip, and IV Skew.

    Dealer GEX convention:
      Call GEX = +Gamma * CE_OI * lot_size * Spot^2 * 0.01  (INR per 1% spot move)
      Put  GEX = -Gamma * PE_OI * lot_size * Spot^2 * 0.01  (INR per 1% spot move)
    """
    ivr_meta = compute_iv_rank(india_vix)
    if not rows or spot <= 0:
        return {
            "net_gex_cr": 0.0,
            "gamma_flip": round(spot, 2),
            "iv_skew": 0.0,
            "ivr": ivr_meta["ivr"],
            "vix_52w_low": ivr_meta["vix_52w_low"],
            "vix_52w_high": ivr_meta["vix_52w_high"],
            "strategy_regime": ivr_meta["strategy_regime"],
            "dealer_regime": "NEUTRAL",
        }

    scale = spot * spot * 0.01
    net_gex_inr = 0.0
    otm_put_ivs: List[float] = []
    otm_call_ivs: List[float] = []

    for r in rows:
        ce_gamma = float(r.get("ce_gamma") or 0.0)
        pe_gamma = float(r.get("pe_gamma") or 0.0)
        ce_oi = int(r.get("ce_oi") or 0)
        pe_oi = int(r.get("pe_oi") or 0)
        # Exchange OI is in contracts/shares; normalize scale cleanly into INR Cr
        ce_gex = (ce_gamma * ce_oi * scale) / 1e7
        pe_gex = -(pe_gamma * pe_oi * scale) / 1e7
        net_row = round(ce_gex + pe_gex, 2)
        r["ce_gex_cr"] = round(ce_gex, 2)
        r["pe_gex_cr"] = round(pe_gex, 2)
        r["net_gex_cr"] = net_row
        net_gex_inr += net_row

        strike = float(r.get("strike") or spot)
        if strike < spot and float(r.get("pe_iv") or 0) > 0:
            otm_put_ivs.append(float(r["pe_iv"]))
        elif strike > spot and float(r.get("ce_iv") or 0) > 0:
            otm_call_ivs.append(float(r["ce_iv"]))

    # Find Gamma Flip Strike (sign change crossing nearest Spot)
    gamma_flip: Optional[float] = None
    best_dist = float("inf")
    for idx in range(len(rows) - 1):
        g1 = float(rows[idx].get("net_gex_cr") or 0.0)
        g2 = float(rows[idx + 1].get("net_gex_cr") or 0.0)
        k1 = float(rows[idx]["strike"])
        k2 = float(rows[idx + 1]["strike"])
        if (g1 <= 0 <= g2) or (g2 <= 0 <= g1):
            frac = abs(g1) / max(abs(g1) + abs(g2), 1e-6)
            cross = round(k1 + frac * (k2 - k1), 2)
            if abs(cross - spot) < best_dist:
                best_dist = abs(cross - spot)
                gamma_flip = cross
    if gamma_flip is None:
        max_abs_row = max(rows, key=lambda x: abs(float(x.get("net_gex_cr") or 0.0)))
        gamma_flip = float(max_abs_row["strike"])

    avg_put_iv = sum(otm_put_ivs) / len(otm_put_ivs) if otm_put_ivs else 0.0
    avg_call_iv = sum(otm_call_ivs) / len(otm_call_ivs) if otm_call_ivs else 0.0
    iv_skew = round(avg_put_iv - avg_call_iv, 2) if (otm_put_ivs and otm_call_ivs) else 0.0
    net_gex_cr = round(net_gex_inr, 2)
    dealer_regime = "POSITIVE_GAMMA_PIN" if net_gex_cr > 0 else ("NEGATIVE_GAMMA_TREND" if net_gex_cr < 0 else "NEUTRAL")

    return {
        "net_gex_cr": net_gex_cr,
        "gamma_flip": int(round(gamma_flip)) if abs(gamma_flip - round(gamma_flip)) < 0.5 else round(gamma_flip, 2),
        "iv_skew": iv_skew,
        "ivr": ivr_meta["ivr"],
        "vix_52w_low": ivr_meta["vix_52w_low"],
        "vix_52w_high": ivr_meta["vix_52w_high"],
        "strategy_regime": ivr_meta["strategy_regime"],
        "dealer_regime": dealer_regime,
    }
