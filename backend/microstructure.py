"""Quantitative Microstructure Engine: CVD, Orderbook Imbalance, FVG & Liquidity Sweeps.

Used by entry.py, exit.py, ticket.py, and facts.py to anchor NSE 2026 Limit-Order
entries against institutional smart-money flow instead of blind market orders.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from brokers import manager as broker_manager
from brokers.angelone import AngelOneBrokerAdapter, resolve_angel_symbol
from skills.india_market import bare_nse_symbol, fetch_intraday_bars, format_inr, normalize_nse_symbol

_MICRO_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}


def analyze_microstructure(symbol: str = "^NSEI") -> Dict[str, Any]:
    ysym = normalize_nse_symbol(symbol)
    disp = bare_nse_symbol(ysym)
    cached = _MICRO_CACHE.get(ysym)
    if cached and (time.time() - cached[0]) < 25.0:
        return cached[1]

    # 1. Fetch 5m & 15m bars cleanly for multi-bar CVD, FVG & Session Liquidity Sweeps
    bars_doc = fetch_intraday_bars(ysym, rng="5d", interval="5m")
    bars: List[Dict[str, float]] = bars_doc.get("bars") or []
    spot = float(bars_doc.get("spot") or 0.0)
    atr14 = float(bars_doc.get("atr14") or (spot * 0.0025))

    # Cumulative Volume Delta (CVD) over latest session (~75 5m bars)
    session_bars = bars[-75:] if len(bars) >= 75 else bars
    cvd = 0.0
    tot_vol = 0.0
    for b in session_bars:
        hi, lo, cl, vol = float(b["h"]), float(b["l"]), float(b["c"]), float(b.get("v") or 0.0)
        rng = hi - lo
        if rng > 0 and vol > 0:
            delta_frac = ((cl - lo) - (hi - cl)) / rng  # in [-1, +1]
            cvd += delta_frac * vol
            tot_vol += vol
    cvd_pct = round((cvd / tot_vol) * 100.0, 2) if tot_vol > 0 else 0.0
    cvd_trend = "ACCUMULATION" if cvd_pct >= 8.0 else ("DISTRIBUTION" if cvd_pct <= -8.0 else "NEUTRAL")

    # Fair Value Gaps (FVG): 3-candle imbalance zones in recent 40 bars
    recent = bars[-40:] if len(bars) >= 40 else bars
    fvg_zones: List[Dict[str, Any]] = []
    for i in range(2, len(recent)):
        c0, c2 = recent[i - 2], recent[i]
        if c2["l"] > c0["h"]:
            fvg_zones.append({
                "type": "BULLISH_FVG",
                "low": round(c0["h"], 2),
                "high": round(c2["l"], 2),
                "mid": round((c0["h"] + c2["l"]) / 2.0, 2),
            })
        elif c2["h"] < c0["l"]:
            fvg_zones.append({
                "type": "BEARISH_FVG",
                "low": round(c2["h"], 2),
                "high": round(c0["l"], 2),
                "mid": round((c2["h"] + c0["l"]) / 2.0, 2),
            })
    latest_fvg = fvg_zones[-1] if fvg_zones else None

    # Liquidity Sweep vs Prior Session High/Low
    sweep = "NONE"
    if len(bars) >= 90:
        prev_sess = bars[-150:-75] if len(bars) >= 150 else bars[:-75]
        cur_sess = bars[-75:]
        if prev_sess and cur_sess:
            prev_hi = max(b["h"] for b in prev_sess)
            prev_lo = min(b["l"] for b in prev_sess)
            cur_hi = max(b["h"] for b in cur_sess)
            cur_lo = min(b["l"] for b in cur_sess)
            last_c = cur_sess[-1]["c"]
            if cur_lo < prev_lo and last_c > prev_lo:
                sweep = "BULL_SWEEP_RECLAIM"
            elif cur_hi > prev_hi and last_c < prev_hi:
                sweep = "BEAR_SWEEP_REJECTION"

    # SmartAPI L1/L5 Orderbook Imbalance (totBuyQuan vs totSellQuan)
    tot_buy_q = 0
    tot_sell_q = 0
    best_bid = 0.0
    best_ask = 0.0
    ob_imbalance_pct = 0.0
    ob_source = "CVD Bar Flow"
    try:
        angel = broker_manager.get_adapter("angelone")
        mapped = resolve_angel_symbol(ysym)
        tok = mapped.get("symboltoken")
        if isinstance(angel, AngelOneBrokerAdapter) and angel.is_configured and tok:
            q_map = angel.get_batch_quotes({mapped["exchange"]: [tok]}, mode="FULL")
            item = q_map.get(tok) or {}
            tot_buy_q = int(item.get("totBuyQuan") or 0)
            tot_sell_q = int(item.get("totSellQuan") or 0)
            best_bid = float((((item.get("depth") or {}).get("buy") or [{}])[0]).get("price") or 0.0)
            best_ask = float((((item.get("depth") or {}).get("sell") or [{}])[0]).get("price") or 0.0)
            if (tot_buy_q + tot_sell_q) > 0:
                ob_imbalance_pct = round(((tot_buy_q - tot_sell_q) / (tot_buy_q + tot_sell_q)) * 100.0, 2)
                ob_source = "Angel One SmartAPI L5 Depth"
            if float(item.get("ltp") or 0) > 0:
                spot = float(item["ltp"])
    except Exception:
        pass

    if ob_source != "Angel One SmartAPI L5 Depth":
        # Outside live depth or on index without L5 book, use signed intraday CVD pressure
        ob_imbalance_pct = cvd_pct

    # Anchor NSE 2026 Limit-Order entry near Best Bid/FVG mid instead of chasing Market orders
    bullish_micro = (cvd_pct >= 0 and ob_imbalance_pct >= -10) or sweep == "BULL_SWEEP_RECLAIM"
    limit_anchor = round(best_bid if (bullish_micro and best_bid > 0) else (best_ask if (not bullish_micro and best_ask > 0) else spot), 2)
    if latest_fvg and abs(latest_fvg["mid"] - spot) <= atr14 * 1.5:
        limit_anchor = round((limit_anchor + latest_fvg["mid"]) / 2.0, 2)

    micro_bias = "BULLISH" if (cvd_pct + ob_imbalance_pct * 0.5) >= 2.0 or sweep == "BULL_SWEEP_RECLAIM" else (
        "BEARISH" if (cvd_pct + ob_imbalance_pct * 0.5) <= -2.0 or sweep == "BEAR_SWEEP_REJECTION" else "NEUTRAL"
    )

    out = {
        "symbol": ysym,
        "display_symbol": disp,
        "spot": round(spot, 2),
        "cvd": round(cvd, 0),
        "cvd_pct": cvd_pct,
        "cvd_trend": cvd_trend,
        "orderbook_imbalance_pct": ob_imbalance_pct,
        "tot_buy_qty": tot_buy_q,
        "tot_sell_qty": tot_sell_q,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "ob_source": ob_source,
        "fvg_count": len(fvg_zones),
        "latest_fvg": latest_fvg,
        "liquidity_sweep": sweep,
        "limit_entry_price": limit_anchor,
        "limit_entry_inr": format_inr(limit_anchor),
        "micro_bias": micro_bias,
    }
    _MICRO_CACHE[ysym] = (time.time(), out)
    return out
