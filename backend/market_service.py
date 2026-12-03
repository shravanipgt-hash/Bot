"""Live Indian Market Data, Option Chain, Heatmap & 11-Skill Orchestrator."""

from __future__ import annotations

import datetime as _dt
import math
import os
import re
import time
from typing import Any, Dict, List, Optional

from skills import alerts, check, entry, exit as exit_skill, facts, news, ptr, scan, size, ticket, timemachine
from skills.india_market import (
    NIFTY50_UNIVERSE,
    bare_nse_symbol,
    format_inr,
    ist_now,
    live_quote_yf,
    lot_size_for,
    normalize_nse_symbol,
    nse_api_get,
    strike_step_for,
    to_ist,
    yahoo_chart_get,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TRADER_DIR = os.path.join(BASE_DIR, "trader")

# Lightweight TTL cache so rapid UI tab switching stays responsive without stale prices
_CACHE: Dict[str, tuple[float, Any]] = {}


def _cache_get(key: str, ttl: float) -> Optional[Any]:
    item = _CACHE.get(key)
    if item and (time.time() - item[0]) < ttl:
        return item[1]
    return None


def _cache_set(key: str, val: Any) -> Any:
    _CACHE[key] = (time.time(), val)
    return val


def get_indices_snapshot() -> Dict[str, Any]:
    cached = _cache_get("indices", 20.0)
    if cached:
        # Always update live clock even on cached quotes
        cached["market"] = alerts.market_status_ist()
        return cached

    targets = [
        ("NIFTY 50", "^NSEI"),
        ("BANKNIFTY", "^NSEBANK"),
        ("FINNIFTY", "NIFTY_FIN_SERVICE.NS"),
        ("INDIA VIX", "^INDIAVIX"),
    ]
    indices = []
    for label, sym in targets:
        try:
            q = live_quote_yf(sym)
            q["name"] = label
            q["price_inr"] = format_inr(q["price"])
            indices.append(q)
        except Exception as exc:
            indices.append({
                "name": label,
                "symbol": sym,
                "display_symbol": label,
                "price": None,
                "change": 0.0,
                "change_pct": 0.0,
                "error": str(exc),
            })

    res = {
        "indices": indices,
        "market": alerts.market_status_ist(),
        "currency": "INR",
        "timezone": "IST",
    }
    return _cache_set("indices", res)


def _ema(values: List[float], period: int) -> List[Optional[float]]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out: List[Optional[float]] = []
    ema_val: Optional[float] = None
    for i, v in enumerate(values):
        if i + 1 < period:
            out.append(None)
        elif i + 1 == period:
            ema_val = sum(values[:period]) / period
            out.append(round(ema_val, 2))
        else:
            ema_val = (v * k) + (ema_val * (1 - k))  # type: ignore[operator]
            out.append(round(ema_val, 2))
    return out


def get_candles(symbol: str = "^NSEI", interval: str = "5m") -> Dict[str, Any]:
    ysym = normalize_nse_symbol(symbol)
    rng_map = {"1m": "5d", "5m": "5d", "15m": "1mo", "1h": "3mo", "1d": "1y", "1D": "1y"}
    yf_interval = "1d" if interval.lower() == "1d" else interval
    rng = rng_map.get(interval, "5d")

    cache_key = f"candles:{ysym}:{yf_interval}:{rng}"
    cached = _cache_get(cache_key, 25.0)
    if cached:
        return cached

    doc = yahoo_chart_get(ysym, rng=rng, interval=yf_interval)
    res0 = ((doc.get("chart") or {}).get("result") or [None])[0]
    if not res0:
        raise RuntimeError(f"No candle data returned for {ysym}")

    meta = res0.get("meta") or {}
    stamps = res0.get("timestamp") or []
    q = ((res0.get("indicators") or {}).get("quote") or [{}])[0] or {}
    opens = q.get("open") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    closes = q.get("close") or []
    vols = q.get("volume") or []

    candles = []
    seen_t = set()
    for i, ts in enumerate(stamps):
        if ts is None:
            continue
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        o = opens[i] if i < len(opens) and opens[i] is not None else c
        h = highs[i] if i < len(highs) and highs[i] is not None else c
        l = lows[i] if i < len(lows) and lows[i] is not None else c
        v = vols[i] if i < len(vols) and vols[i] is not None else 0
        # Shift timestamp to IST offset (+19800s) for Lightweight Charts display in IST wall-clock
        ist_ts = int(ts) + 19800
        if ist_ts in seen_t:
            continue
        seen_t.add(ist_ts)
        candles.append({
            "time": ist_ts,
            "open": round(float(o), 2),
            "high": round(float(h), 2),
            "low": round(float(l), 2),
            "close": round(float(c), 2),
            "volume": int(v),
        })

    candles.sort(key=lambda x: x["time"])
    close_list = [x["close"] for x in candles]
    ema9 = _ema(close_list, 9)
    ema21 = _ema(close_list, 21)

    for idx, bar in enumerate(candles):
        bar["ema9"] = ema9[idx]
        bar["ema21"] = ema21[idx]

    last_close = close_list[-1] if close_list else 0.0
    prev_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or last_close)
    spot = float(meta.get("regularMarketPrice") or last_close)
    chg = round(spot - prev_close, 2)
    chg_pct = round((chg / prev_close) * 100, 2) if prev_close else 0.0

    result = {
        "symbol": ysym,
        "display_symbol": bare_nse_symbol(ysym),
        "interval": interval,
        "currency": "INR",
        "timezone": "IST",
        "spot": round(spot, 2),
        "prev_close": round(prev_close, 2),
        "change": chg,
        "change_pct": chg_pct,
        "candles": candles[-240:],
    }
    return _cache_set(cache_key, result)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _bs_option_price(spot: float, strike: float, t_years: float, r: float, sigma: float, is_call: bool) -> tuple[float, float]:
    if t_years <= 0 or sigma <= 0:
        intrinsic = max(spot - strike, 0.0) if is_call else max(strike - spot, 0.0)
        return round(max(intrinsic, 0.5), 2), (0.5 if is_call else -0.5)
    d1 = (math.log(spot / strike) + (r + 0.5 * sigma * sigma) * t_years) / (sigma * math.sqrt(t_years))
    d2 = d1 - sigma * math.sqrt(t_years)
    if is_call:
        price = spot * _norm_cdf(d1) - strike * math.exp(-r * t_years) * _norm_cdf(d2)
        delta = _norm_cdf(d1)
    else:
        price = strike * math.exp(-r * t_years) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
    return round(max(price, 0.5), 2), round(delta, 2)


def get_option_chain(symbol: str = "NIFTY", expiry: Optional[str] = None) -> Dict[str, Any]:
    import option_chain

    return option_chain.get_option_chain_full(symbol=symbol, expiry=expiry)


def get_heatmap() -> Dict[str, Any]:
    cached = _cache_get("heatmap", 45.0)
    if cached:
        return cached

    items = []
    # Fetch top 20 NIFTY 50 stocks via batch yfinance download for speed
    sample = NIFTY50_UNIVERSE[:20]
    try:
        import yfinance as yf
        syms = [s for s, _, _ in sample]
        df = yf.download(syms, period="5d", interval="1d", group_by="ticker", progress=False, threads=True)
        for sym, name, sector in sample:
            try:
                sub = df[sym] if len(syms) > 1 else df
                closes = sub["Close"].dropna()
                if len(closes) >= 2:
                    last_p = float(closes.iloc[-1])
                    prev_p = float(closes.iloc[-2])
                    chg_pct = round((last_p / prev_p - 1) * 100, 2) if prev_p else 0.0
                    items.append({
                        "symbol": sym,
                        "display_symbol": bare_nse_symbol(sym),
                        "name": name,
                        "sector": sector,
                        "price": round(last_p, 2),
                        "price_inr": format_inr(last_p),
                        "change_pct": chg_pct,
                    })
            except Exception:
                continue
    except Exception:
        pass

    if not items:
        for sym, name, sector in sample[:8]:
            try:
                q = live_quote_yf(sym)
                items.append({
                    "symbol": sym,
                    "display_symbol": bare_nse_symbol(sym),
                    "name": name,
                    "sector": sector,
                    "price": q["price"],
                    "price_inr": format_inr(q["price"]),
                    "change_pct": q["change_pct"],
                })
            except Exception:
                continue

    items.sort(key=lambda x: x["change_pct"], reverse=True)
    res = {
        "as_of_ist": ist_now().strftime("%Y-%m-%d %H:%M:%S IST"),
        "count": len(items),
        "items": items,
    }
    return _cache_set("heatmap", res)


def resolve_symbol_from_prompt(prompt: str, fallback: str = "^NSEI") -> str:
    txt = (prompt or "").upper()
    if "BANKNIFTY" in txt or "BANK NIFTY" in txt:
        return "^NSEBANK"
    if "FINNIFTY" in txt or "FIN NIFTY" in txt:
        return "NIFTY_FIN_SERVICE.NS"
    if "NIFTY" in txt:
        return "^NSEI"
    for sym, name, _ in NIFTY50_UNIVERSE:
        bare = bare_nse_symbol(sym)
        if re.search(rf"\b{re.escape(bare)}\b", txt):
            return sym
    # Check custom uppercase ticker token
    for tok in re.findall(r"\b[A-Z]{3,12}\b", txt):
        if tok not in {"ANALYSE", "ANALYZE", "FIND", "BEST", "OPTIONS", "TRADING", "OPPORTUNITY",
                       "STOCK", "TRADE", "SHOW", "CHECK", "BUY", "SELL", "THE", "AND", "FOR", "WITH"}:
            return normalize_nse_symbol(tok)
    return normalize_nse_symbol(fallback)


def run_full_analysis(
    prompt: str = "Analyse NIFTY and find the best options trading opportunity.",
    symbol: Optional[str] = None,
    trading_mode: str = "paper",
) -> Dict[str, Any]:
    """Execute all 11 Day Trader skills sequentially via Multi-Agent Orchestrator."""
    import orchestrator
    import sys

    return orchestrator.run_sequential_pipeline(
        prompt=prompt,
        symbol=symbol,
        trading_mode=trading_mode,
        market_svc=sys.modules[__name__],
    )


def get_performance_and_trades(include_broker: bool = True) -> Dict[str, Any]:
    trades_path = os.path.join(TRADER_DIR, "trades.json")
    portfolio_path = os.path.join(TRADER_DIR, "portfolio.json")
    trades_doc = ticket.read_json(trades_path, {"initial_capital": 500000.0, "trades": []}) or {}
    pf_doc = ticket.read_json(portfolio_path, {"cash": 500000.0, "initial_capital": 500000.0, "positions": []}) or {}
    trade_list = trades_doc.get("trades", [])

    # Batch fetch Angel One live LTPs for open NSE equities when connected
    eq_ltp_map: Dict[str, float] = {}
    broker_positions: List[Dict[str, Any]] = []
    broker_holdings: List[Dict[str, Any]] = []
    broker_connected = False
    try:
        from brokers import manager as broker_manager
        from brokers.angelone import AngelOneBrokerAdapter, resolve_angel_symbol
        angel = broker_manager.get_adapter("angelone")
        if isinstance(angel, AngelOneBrokerAdapter) and angel.is_configured:
            open_eq_syms = [
                str(t.get("symbol"))
                for t in trade_list
                if "OPEN" in str(t.get("status", ""))
                and t.get("symbol")
                and "CE" not in str(t.get("instrument", "")).upper()
                and "PE" not in str(t.get("instrument", "")).upper()
            ]
            toks_to_sym: Dict[str, str] = {}
            toks = []
            for s in dict.fromkeys(open_eq_syms):
                tok = resolve_angel_symbol(s).get("symboltoken")
                if tok:
                    toks.append(tok)
                    toks_to_sym[tok] = s
            if toks:
                raw_q = angel.get_batch_quotes({"NSE": toks}, mode="FULL")
                for tok, qitem in raw_q.items():
                    if float(qitem.get("ltp") or 0) > 0:
                        eq_ltp_map[toks_to_sym[tok]] = float(qitem["ltp"])
            if include_broker:
                cached_br = _cache_get("broker_pos_hold", 15.0)
                if cached_br is None:
                    pos = angel.get_positions()
                    hold = angel.get_holdings()
                    cached_br = {"pos": pos, "hold": hold.get("holdings") or [], "ok": True}
                    _cache_set("broker_pos_hold", cached_br)
                broker_positions = cached_br["pos"]
                broker_holdings = cached_br["hold"]
                broker_connected = cached_br["ok"]
    except Exception:
        pass

    # Compute live MTM for ALL OPEN (PAPER) Equity & Option trades
    open_mtm = 0.0
    mtm_cache: Dict[str, float] = {}
    enriched_trades = []
    open_positions = []
    for t in trade_list[:35]:
        row = dict(t)
        if "OPEN" in str(row.get("status", "")) and row.get("symbol"):
            sym = str(row["symbol"])
            inst = str(row.get("instrument") or sym)
            is_opt = "CE" in inst.upper() or "PE" in inst.upper()
            ltp: Optional[float] = None
            try:
                if is_opt:
                    cache_k = f"mtm_opt:{sym}:{inst}"
                    ltp = _cache_get(cache_k, 20.0)
                    if ltp is None:
                        import option_chain
                        ltp = option_chain.lookup_option_ltp(sym, inst)
                        if ltp is not None:
                            _cache_set(cache_k, ltp)
                else:
                    ltp = eq_ltp_map.get(sym)
                    if ltp is None:
                        if sym not in mtm_cache:
                            cached_q = _cache_get(f"mtm:{sym}", 25.0)
                            if cached_q is None:
                                cached_q = float(live_quote_yf(sym)["price"])
                                _cache_set(f"mtm:{sym}", cached_q)
                            mtm_cache[sym] = cached_q
                        ltp = mtm_cache[sym]
            except Exception:
                ltp = None

            entry_p = float(row.get("entry") or 0.0)
            curr_p = round(float(ltp if ltp is not None else entry_p), 2)
            qty = int(row.get("qty") or 1)
            side_sign = 1.0 if str(row.get("type", "BUY")).upper() == "BUY" else -1.0
            u_pnl = round((curr_p - entry_p) * qty * side_sign, 2)
            row["current_ltp"] = curr_p
            row["current_ltp_inr"] = format_inr(curr_p)
            row["pnl"] = u_pnl
            row["pnl_inr"] = format_inr(u_pnl)
            open_mtm += u_pnl
            open_positions.append(row)
        else:
            row["current_ltp"] = row.get("exit") or row.get("entry")
            row["current_ltp_inr"] = format_inr(float(row["current_ltp"] or 0.0))
            row["pnl_inr"] = format_inr(float(row.get("pnl") or 0.0))
        enriched_trades.append(row)

    closed = [t for t in trade_list if t.get("pnl") is not None and "OPEN" not in str(t.get("status", ""))]
    wins = [t for t in closed if float(t.get("pnl", 0)) > 0]
    realized_pnl = round(sum(float(t.get("pnl", 0)) for t in closed), 2)
    total_costs = round(sum(float(t.get("charges", 0) or 0) + float(t.get("slippage", 0) or 0) for t in closed), 2)
    unrealized_pnl = round(open_mtm, 2)
    total_pnl = round(realized_pnl + unrealized_pnl, 2)
    win_rate = round((len(wins) / len(closed) * 100.0), 1) if closed else 0.0
    consec_losses = check._consecutive_losses_today(ist_now().date().isoformat())

    # Build equity curve chronologically
    base_cap = float(trades_doc.get("initial_capital") or 500000.0)
    equity = base_cap
    peak = base_cap
    max_dd = 0.0
    curve = [{"label": "Start", "value": round(equity, 2)}]
    for idx, t in enumerate(reversed(closed), 1):
        equity += float(t.get("pnl", 0))
        peak = max(peak, equity)
        dd = ((peak - equity) / peak * 100.0) if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        curve.append({
            "label": f"{t.get('date', '')} {t.get('time', '')}".strip() or f"T{idx}",
            "value": round(equity, 2),
        })
    if unrealized_pnl != 0.0:
        curve.append({"label": "Live MTM", "value": round(equity + unrealized_pnl, 2)})

    return {
        "win_rate_pct": win_rate,
        "realized_pnl": realized_pnl,
        "realized_pnl_inr": format_inr(realized_pnl),
        "total_charges_slippage": total_costs,
        "total_charges_slippage_inr": format_inr(total_costs),
        "slippage_pct": 0.05,
        "consecutive_losses_today": consec_losses,
        "three_strike_locked": consec_losses >= 3,
        "unrealized_pnl": unrealized_pnl,
        "unrealized_pnl_inr": format_inr(unrealized_pnl),
        "total_pnl": total_pnl,
        "total_pnl_inr": format_inr(total_pnl),
        "max_drawdown_pct": round(max_dd, 2),
        "total_trades": len(trade_list),
        "open_count": len(open_positions),
        "closed_count": len(closed),
        "capital": round(base_cap + total_pnl, 2),
        "capital_inr": format_inr(base_cap + total_pnl),
        "cash_inr": format_inr(float(pf_doc.get("cash") or base_cap)),
        "equity_curve": curve,
        "open_positions": open_positions,
        "recent_trades": enriched_trades[:20],
        "broker_connected": broker_connected,
        "broker_positions": broker_positions,
        "broker_holdings": broker_holdings,
    }
