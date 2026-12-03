"""Institutional Live NSE Option Chain Engine (Angel One SmartAPI NFO + NSE + BS Greeks Fallback).

Priority order:
1. Angel One SmartAPI LIVE (when connected): looks up real NFO OPTIDX/OPTSTK tokens
   from cached backend/data/scrip_master.json and batch-fetches MODE='FULL' quotes
   (LTP, Open Interest, Volume, Best Bid/Ask, Net Change), solving implied volatility
   and Black-Scholes Greeks from real exchange prices.
2. NSE India official Option Chain JSON fallback.
3. Live spot + India VIX Black-Scholes calibrated 31-strike ladder fallback.

2026 Lot Sizes:
  NIFTY: 65 | BANKNIFTY: 30 | FINNIFTY: 60 | MIDCPNIFTY: 120
"""

from __future__ import annotations

import datetime as _dt
import math
import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional

from brokers import manager as broker_manager
from brokers.angelone import AngelOneBrokerAdapter, get_scrip_index
from skills.india_market import (
    bare_nse_symbol,
    black_scholes_greeks,
    format_inr,
    ist_now,
    live_quote_yf,
    lot_size_for,
    normalize_nse_symbol,
    nse_api_get,
    strike_step_for,
)

_OC_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}

INDEX_NSE_NAMES = {
    "^NSEI": "NIFTY",
    "^NSEBANK": "BANKNIFTY",
    "NIFTY_FIN_SERVICE.NS": "FINNIFTY",
    "^CNXFIN": "FINNIFTY",
    "^NSEMDCP50": "MIDCPNIFTY",
}


def _generate_expiries(now_date: _dt.date) -> List[str]:
    """Generate upcoming 4 weekly + 2 monthly expiries formatted as DDMMMYYYY."""
    expiries: List[str] = []
    d = now_date
    for _ in range(45):
        if d.weekday() == 1:  # Tuesday weekly NIFTY expiry in 2026
            expiries.append(d.strftime("%d%b%Y").upper())
            if len(expiries) >= 5:
                break
        d += _dt.timedelta(days=1)
    if not expiries:
        expiries.append((now_date + _dt.timedelta(days=5)).strftime("%d%b%Y").upper())
    return expiries


def _parse_any_expiry(exp_str: str) -> _dt.date:
    for fmt in ("%d%b%Y", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(exp_str.strip().upper(), fmt).date()
        except ValueError:
            pass
    return ist_now().date() + _dt.timedelta(days=5)


def _solve_implied_vol(market_price: float, spot: float, strike: float, t_years: float, is_call: bool, fallback_vix: float) -> float:
    """Fast bisection solver extracting IV% directly from real Angel One exchange option LTP."""
    if market_price <= 0.5 or spot <= 0 or strike <= 0 or t_years <= 0:
        return round(fallback_vix, 2)
    intrinsic = max(spot - strike, 0.0) if is_call else max(strike - spot, 0.0)
    if market_price <= intrinsic + 0.25:
        return round(max(8.0, fallback_vix * 0.85), 2)

    lo, hi = 0.04, 1.50
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        px = black_scholes_greeks(spot, strike, t_years, 0.068, mid, is_call=is_call)["price"]
        if px < market_price:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi) * 100.0, 2)


def _compute_max_pain(rows: List[Dict[str, Any]]) -> int:
    if not rows:
        return 0
    best_strike = rows[len(rows) // 2]["strike"]
    min_pain = float("inf")
    for candidate in rows:
        k = candidate["strike"]
        pain = 0.0
        for r in rows:
            s = r["strike"]
            if k > s:
                pain += (k - s) * r["ce_oi"]
            elif k < s:
                pain += (s - k) * r["pe_oi"]
        if pain < min_pain:
            min_pain = pain
            best_strike = k
    return int(best_strike)


def _dynamic_equity_step(spot: float) -> int:
    if spot >= 10000:
        return 100
    if spot >= 4000:
        return 50
    if spot >= 1500:
        return 20
    if spot >= 500:
        return 10
    return 5


def _match_expiry(expiries: List[str], requested: Optional[str]) -> str:
    if not expiries:
        return ""
    if not requested:
        return expiries[0]
    req_up = requested.strip().upper()
    if req_up in expiries:
        return req_up
    req_dt = _parse_any_expiry(requested)
    for e in expiries:
        if _parse_any_expiry(e) == req_dt:
            return e
    return expiries[0]


def get_option_chain_full(symbol: str = "NIFTY", expiry: Optional[str] = None) -> Dict[str, Any]:
    ysym = normalize_nse_symbol(symbol)
    disp = bare_nse_symbol(ysym)
    cache_key = f"oc:{ysym}:{expiry or 'nearest'}"
    cached = _OC_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < 20.0:
        return cached[1]

    # Live Spot & India VIX (prefer Angel One live quote if configured)
    angel = broker_manager.get_adapter("angelone")
    angel_active = isinstance(angel, AngelOneBrokerAdapter) and angel.is_configured

    if angel_active:
        lq = angel.get_ltp(ysym)
        spot = float(lq["ltp"])
        chg_pct = float(lq.get("change_pct") or 0.0)
        try:
            vq = angel.get_ltp("^INDIAVIX")
            vix = float(vq["ltp"])
        except Exception:
            vix = 15.0
    else:
        q = live_quote_yf(ysym)
        spot = float(q["price"])
        chg_pct = float(q["change_pct"])
        try:
            vix = float(live_quote_yf("^INDIAVIX")["price"])
        except Exception:
            vix = 15.0

    lot_sz = lot_size_for(ysym)
    step = strike_step_for(ysym) if ysym in INDEX_NSE_NAMES else _dynamic_equity_step(spot)
    atm = int(round(spot / step) * step)
    nse_sym = INDEX_NSE_NAMES.get(ysym, disp).upper()

    # 1. PRIORITY: Real Exchange Option Chain via Angel One SmartAPI Scrip Master + Batch FULL Quote
    if angel_active:
        try:
            s_idx = get_scrip_index()
            u_meta = (s_idx.get("opt_map") or {}).get(nse_sym)
            if u_meta and u_meta.get("expiries"):
                today_d = ist_now().date()
                valid_exps = [e for e in u_meta["expiries"] if _parse_any_expiry(e) >= today_d] or u_meta["expiries"]
                sel_exp = _match_expiry(valid_exps, expiry)
                strike_map = (u_meta.get("by_expiry") or {}).get(sel_exp, {})

                if strike_map:
                    all_strikes = sorted(strike_map.keys())
                    # Update real step/ATM from exchange strikes
                    nearest_atm = min(all_strikes, key=lambda k: abs(k - spot))
                    atm = int(nearest_atm) if abs(nearest_atm - round(nearest_atm)) < 0.01 else round(nearest_atm, 2)
                    atm_idx = all_strikes.index(nearest_atm)
                    lo_idx = max(0, atm_idx - 15)
                    hi_idx = min(len(all_strikes), atm_idx + 16)
                    window_strikes = all_strikes[lo_idx:hi_idx]

                    # Gather NFO tokens for all CE & PE contracts in window (max 62 tokens -> 2 API batch calls)
                    nfo_tokens: List[str] = []
                    for st in window_strikes:
                        rec = strike_map[st]
                        if rec.get("CE", {}).get("token"):
                            nfo_tokens.append(rec["CE"]["token"])
                        if rec.get("PE", {}).get("token"):
                            nfo_tokens.append(rec["PE"]["token"])

                    quotes = angel.get_batch_quotes({"NFO": nfo_tokens}, mode="FULL") if nfo_tokens else {}
                    if quotes:
                        dte = max((_parse_any_expiry(sel_exp) - today_d).days, 1)
                        t_years = dte / 365.0
                        rows: List[Dict[str, Any]] = []
                        tot_ce_oi = 0
                        tot_pe_oi = 0
                        exch_lot = lot_sz

                        for st in window_strikes:
                            rec = strike_map[st]
                            exch_lot = int(rec.get("lotsize") or exch_lot)
                            ce_meta = rec.get("CE") or {}
                            pe_meta = rec.get("PE") or {}
                            ce_q = quotes.get(str(ce_meta.get("token") or ""), {})
                            pe_q = quotes.get(str(pe_meta.get("token") or ""), {})

                            ce_ltp = round(float(ce_q.get("ltp") or 0.0), 2)
                            pe_ltp = round(float(pe_q.get("ltp") or 0.0), 2)
                            ce_oi = int(ce_q.get("opnInterest") or 0)
                            pe_oi = int(pe_q.get("opnInterest") or 0)
                            ce_vol = int(ce_q.get("tradeVolume") or 0)
                            pe_vol = int(pe_q.get("tradeVolume") or 0)
                            tot_ce_oi += ce_oi
                            tot_pe_oi += pe_oi

                            ce_iv = _solve_implied_vol(ce_ltp, spot, float(st), t_years, True, vix)
                            pe_iv = _solve_implied_vol(pe_ltp, spot, float(st), t_years, False, vix)
                            ce_g = black_scholes_greeks(spot, float(st), t_years, 0.068, max(ce_iv, 6.0) / 100.0, is_call=True)
                            pe_g = black_scholes_greeks(spot, float(st), t_years, 0.068, max(pe_iv, 6.0) / 100.0, is_call=False)

                            ce_bid = float((((ce_q.get("depth") or {}).get("buy") or [{}])[0]).get("price") or 0.0)
                            ce_ask = float((((ce_q.get("depth") or {}).get("sell") or [{}])[0]).get("price") or 0.0)
                            pe_bid = float((((pe_q.get("depth") or {}).get("buy") or [{}])[0]).get("price") or 0.0)
                            pe_ask = float((((pe_q.get("depth") or {}).get("sell") or [{}])[0]).get("price") or 0.0)

                            rows.append({
                                "strike": int(st) if abs(st - round(st)) < 0.01 else round(float(st), 2),
                                "is_atm": st == nearest_atm,
                                "ce_tradingsymbol": ce_meta.get("symbol", ""),
                                "ce_token": ce_meta.get("token", ""),
                                "ce_oi": ce_oi,
                                "ce_oi_chg": 0,
                                "ce_volume": ce_vol,
                                "ce_iv": ce_iv,
                                "ce_ltp": ce_ltp,
                                "ce_chg": round(float(ce_q.get("netChange") or 0.0), 2),
                                "ce_bid": round(ce_bid, 2),
                                "ce_ask": round(ce_ask, 2),
                                "ce_delta": ce_g["delta"],
                                "ce_gamma": ce_g["gamma"],
                                "ce_theta": ce_g["theta"],
                                "ce_vega": ce_g["vega"],
                                "pe_ltp": pe_ltp,
                                "pe_chg": round(float(pe_q.get("netChange") or 0.0), 2),
                                "pe_bid": round(pe_bid, 2),
                                "pe_ask": round(pe_ask, 2),
                                "pe_iv": pe_iv,
                                "pe_volume": pe_vol,
                                "pe_oi_chg": 0,
                                "pe_oi": pe_oi,
                                "pe_delta": pe_g["delta"],
                                "pe_gamma": pe_g["gamma"],
                                "pe_theta": pe_g["theta"],
                                "pe_vega": pe_g["vega"],
                                "pe_tradingsymbol": pe_meta.get("symbol", ""),
                                "pe_token": pe_meta.get("token", ""),
                            })

                        if rows:
                            pcr = round(tot_pe_oi / tot_ce_oi, 2) if tot_ce_oi > 0 else 1.0
                            max_pain = _compute_max_pain(rows)
                            res_strike = max(rows, key=lambda r: r["ce_oi"])["strike"]
                            sup_strike = max(rows, key=lambda r: r["pe_oi"])["strike"]
                            result = {
                                "symbol": ysym,
                                "display_symbol": disp,
                                "spot": round(spot, 2),
                                "spot_inr": format_inr(spot),
                                "change_pct": round(chg_pct, 2),
                                "atm_strike": atm,
                                "lot_size": exch_lot,
                                "strike_step": step,
                                "expiries": valid_exps[:8],
                                "expiry": sel_exp,
                                "india_vix": round(vix, 2),
                                "pcr": pcr,
                                "max_pain": max_pain,
                                "resistance": res_strike,
                                "support": sup_strike,
                                "total_ce_oi": tot_ce_oi,
                                "total_pe_oi": tot_pe_oi,
                                "rows": rows,
                                "feed_status": "LIVE",
                                "execution_blocked": False,
                                "source": "Angel One SmartAPI LIVE (NSE/NFO Exchange)",
                                "as_of_ist": ist_now().strftime("%Y-%m-%d %H:%M:%S IST"),
                            }
                            _OC_CACHE[cache_key] = (time.time(), result)
                            return result
        except Exception:
            pass

    # 2. NSE official option-chain fallback
    is_idx = ysym in INDEX_NSE_NAMES
    ep = (
        f"/api/option-chain-indices?symbol={urllib.parse.quote(nse_sym)}"
        if is_idx
        else f"/api/option-chain-equities?symbol={urllib.parse.quote(nse_sym)}"
    )
    nse_data = nse_api_get(ep, timeout=6)

    if isinstance(nse_data, dict) and (nse_data.get("records") or {}).get("data"):
        recs = nse_data["records"]
        expiries = recs.get("expiryDates") or _generate_expiries(ist_now().date())
        sel_exp = _match_expiry(expiries, expiry)
        rows = []
        tot_ce_oi = 0
        tot_pe_oi = 0
        dte = max((_parse_any_expiry(sel_exp) - ist_now().date()).days, 1)
        t_years = dte / 365.0

        for item in recs["data"]:
            if sel_exp and item.get("expiryDate") != sel_exp:
                continue
            strike = item.get("strikePrice")
            if strike is None or abs(strike - atm) > step * 15:
                continue
            ce = item.get("CE") or {}
            pe = item.get("PE") or {}
            ce_oi = int(ce.get("openInterest") or 0)
            pe_oi = int(pe.get("openInterest") or 0)
            tot_ce_oi += ce_oi
            tot_pe_oi += pe_oi
            ce_iv = round(float(ce.get("impliedVolatility") or vix), 2)
            pe_iv = round(float(pe.get("impliedVolatility") or vix), 2)
            ce_g = black_scholes_greeks(spot, strike, t_years, 0.068, max(ce_iv, 8.0) / 100.0, is_call=True)
            pe_g = black_scholes_greeks(spot, strike, t_years, 0.068, max(pe_iv, 8.0) / 100.0, is_call=False)
            rows.append({
                "strike": int(strike),
                "is_atm": int(strike) == atm,
                "ce_oi": ce_oi,
                "ce_oi_chg": int(ce.get("changeinOpenInterest") or 0),
                "ce_volume": int(ce.get("totalTradedVolume") or 0),
                "ce_iv": ce_iv,
                "ce_ltp": round(float(ce.get("lastPrice") or 0.0), 2),
                "ce_chg": round(float(ce.get("change") or 0), 2),
                "ce_bid": round(float(ce.get("bidprice") or 0), 2),
                "ce_ask": round(float(ce.get("askPrice") or 0), 2),
                "ce_delta": ce_g["delta"],
                "ce_gamma": ce_g["gamma"],
                "ce_theta": ce_g["theta"],
                "ce_vega": ce_g["vega"],
                "pe_ltp": round(float(pe.get("lastPrice") or 0.0), 2),
                "pe_chg": round(float(pe.get("change") or 0), 2),
                "pe_bid": round(float(pe.get("bidprice") or 0), 2),
                "pe_ask": round(float(pe.get("askPrice") or 0), 2),
                "pe_iv": pe_iv,
                "pe_volume": int(pe.get("totalTradedVolume") or 0),
                "pe_oi_chg": int(pe.get("changeinOpenInterest") or 0),
                "pe_oi": pe_oi,
                "pe_delta": pe_g["delta"],
                "pe_gamma": pe_g["gamma"],
                "pe_theta": pe_g["theta"],
                "pe_vega": pe_g["vega"],
            })

        if rows:
            rows.sort(key=lambda r: r["strike"])
            pcr = round(tot_pe_oi / tot_ce_oi, 2) if tot_ce_oi > 0 else 1.0
            max_pain = _compute_max_pain(rows)
            res_strike = max(rows, key=lambda r: r["ce_oi"])["strike"]
            sup_strike = max(rows, key=lambda r: r["pe_oi"])["strike"]
            result = {
                "symbol": ysym,
                "display_symbol": disp,
                "spot": round(spot, 2),
                "spot_inr": format_inr(spot),
                "change_pct": chg_pct,
                "atm_strike": atm,
                "lot_size": lot_sz,
                "strike_step": step,
                "expiries": expiries[:6],
                "expiry": sel_exp,
                "india_vix": round(vix, 2),
                "pcr": pcr,
                "max_pain": max_pain,
                "resistance": res_strike,
                "support": sup_strike,
                "total_ce_oi": tot_ce_oi,
                "total_pe_oi": tot_pe_oi,
                "rows": rows,
                "feed_status": "LIVE",
                "execution_blocked": False,
                "source": "NSE Official Option Chain",
                "as_of_ist": ist_now().strftime("%Y-%m-%d %H:%M:%S IST"),
            }
            _OC_CACHE[cache_key] = (time.time(), result)
            return result

    # 3. FEED_OFFLINE: Never substitute synthetic Black-Scholes premiums as live option LTPs
    expiries = _generate_expiries(ist_now().date())
    sel_exp = _match_expiry(expiries, expiry)
    dte = max((_parse_any_expiry(sel_exp) - ist_now().date()).days, 2)
    t_years = dte / 365.0
    sigma = max(vix, 10.0) / 100.0
    r = 0.068

    rows = []
    for offset in range(-15, 16):
        strike = atm + offset * step
        if strike <= 0:
            continue
        ce_g = black_scholes_greeks(spot, strike, t_years, r, sigma, is_call=True)
        pe_g = black_scholes_greeks(spot, strike, t_years, r, sigma, is_call=False)
        rows.append({
            "strike": int(strike),
            "is_atm": int(strike) == atm,
            "ce_oi": 0,
            "ce_oi_chg": 0,
            "ce_volume": 0,
            "ce_iv": 0.0,
            "ce_ltp": 0.0,
            "ce_chg": 0.0,
            "ce_bid": 0.0,
            "ce_ask": 0.0,
            "ce_delta": ce_g["delta"],
            "ce_gamma": ce_g["gamma"],
            "ce_theta": ce_g["theta"],
            "ce_vega": ce_g["vega"],
            "pe_ltp": 0.0,
            "pe_chg": 0.0,
            "pe_bid": 0.0,
            "pe_ask": 0.0,
            "pe_iv": 0.0,
            "pe_volume": 0,
            "pe_oi_chg": 0,
            "pe_oi": 0,
            "pe_delta": pe_g["delta"],
            "pe_gamma": pe_g["gamma"],
            "pe_theta": pe_g["theta"],
            "pe_vega": pe_g["vega"],
        })

    result = {
        "symbol": ysym,
        "display_symbol": disp,
        "spot": round(spot, 2),
        "spot_inr": format_inr(spot),
        "change_pct": chg_pct,
        "atm_strike": atm,
        "lot_size": lot_sz,
        "strike_step": step,
        "expiries": expiries,
        "expiry": sel_exp,
        "india_vix": round(vix, 2),
        "pcr": 0.0,
        "max_pain": atm,
        "resistance": atm + step * 2,
        "support": max(step, atm - step * 2),
        "total_ce_oi": 0,
        "total_pe_oi": 0,
        "rows": rows,
        "feed_status": "FEED_OFFLINE",
        "execution_blocked": True,
        "source": "FEED_OFFLINE (Live Angel One / NSE Option Chain Unavailable)",
        "as_of_ist": ist_now().strftime("%Y-%m-%d %H:%M:%S IST"),
    }
    _OC_CACHE[cache_key] = (time.time(), result)
    return result


def lookup_option_ltp(symbol: str, instrument_label: str) -> Optional[float]:
    """Fetch current exchange LTP for an option instrument label such as 'NIFTY 50 25,650 CE'."""
    m = re.search(r"([\d,]+(?:\.\d+)?)\s*(CE|PE)\b", (instrument_label or "").upper())
    if not m:
        return None
    strike = float(m.group(1).replace(",", ""))
    opt_type = m.group(2)
    try:
        oc = get_option_chain_full(symbol)
        best_row = min(oc.get("rows", []), key=lambda r: abs(float(r["strike"]) - strike), default=None)
        if best_row and abs(float(best_row["strike"]) - strike) < 1.0:
            val = float(best_row["ce_ltp"] if opt_type == "CE" else best_row["pe_ltp"])
            return val if val > 0 else None
    except Exception:
        return None
    return None
