#!/usr/bin/env python3
"""Full NSE Universe Multi-Stock Scanner for PAAVAN ALGO (INR, IST).

Combines Angel One Scrip Master (all 200+ NSE F&O stocks + NIFTY 500 equities) with
fast parallel batch scanning (yfinance 3M technicals + Angel One FULL exchange LTP
overlay) to return Ranked Best Trade Setups with RSI, Volume Surge, Setup Pattern,
Entry, Stop-Loss, Target 1/2, Risk-Reward ratio, and Conviction %.
"""

import argparse
import concurrent.futures
import json
import os
import sys
import time

from skills.india_market import (
    NIFTY50_UNIVERSE,
    bare_nse_symbol,
    compute_ema,
    compute_rsi,
    format_inr,
    ist_now,
    normalize_nse_symbol,
)

NOTE = "NSE Multi-Stock Scanner: quantitative setups, not investment advice."
_SCAN_CACHE: dict[tuple, tuple[float, dict]] = {}


def _build_full_nse_universe(limit: int = 250) -> list[tuple[str, str, str]]:
    """Build 200+ NSE F&O + NIFTY 500 liquid equity scan universe from Scrip Master."""
    universe: list[tuple[str, str, str]] = list(NIFTY50_UNIVERSE)
    seen = {s for s, _, _ in universe}

    try:
        from brokers.angelone import get_scrip_index
        idx = get_scrip_index()
        eq_map = idx.get("eq_map") or {}
        fno_stocks = idx.get("fno_stocks") or []

        # 1. Include every active NFO OPTSTK underlying that maps to NSE -EQ
        for bare in fno_stocks:
            if bare in eq_map and re_valid_eq(bare):
                ys = f"{bare}.NS"
                if ys not in seen:
                    seen.add(ys)
                    universe.append((ys, eq_map[bare].get("name") or bare, "F&O Equity"))
                    if len(universe) >= limit:
                        return universe

        # 2. Fill remaining slots up to limit with clean NSE equities
        for bare, meta in eq_map.items():
            if len(universe) >= limit:
                break
            if re_valid_eq(bare):
                ys = f"{bare}.NS"
                if ys not in seen:
                    seen.add(ys)
                    universe.append((ys, meta.get("name") or bare, "NSE EQ"))
    except Exception:
        pass

    return universe[:limit]


def re_valid_eq(bare: str) -> bool:
    if not bare or len(bare) > 16 or any(ch.isdigit() for ch in bare):
        return False
    bad_suffix = ("ETF", "BEES", "IETF", "CASE", "NAV", "INAV", "MF")
    return not any(bare.endswith(sfx) for sfx in bad_suffix)


def _analyze_stock_df(sym: str, name: str, sector: str, df, live_quote: dict | None = None) -> dict | None:
    try:
        sub = df[sym] if hasattr(df, "columns") and isinstance(df.columns, object) and sym in df else df
        if sub is None or sub.empty:
            return None
        closes = [float(x) for x in sub["Close"].dropna().tolist()]
        highs = [float(x) for x in sub["High"].dropna().tolist()]
        lows = [float(x) for x in sub["Low"].dropna().tolist()]
        vols = [float(x) for x in sub["Volume"].dropna().tolist()]
        if len(closes) < 22 or len(vols) < 10:
            return None

        last = float(live_quote["ltp"]) if (live_quote and float(live_quote.get("ltp") or 0) > 0) else closes[-1]
        prev = closes[-2] if closes[-1] != last else closes[-2]
        chg_pct = (
            round(float(live_quote["percentChange"]), 2)
            if (live_quote and live_quote.get("percentChange") is not None)
            else (round((last / prev - 1.0) * 100.0, 2) if prev else 0.0)
        )
        cur_vol = float(live_quote.get("tradeVolume") or vols[-1]) if live_quote else vols[-1]

        calc_closes = closes[:-1] + [last]
        ema9 = compute_ema(calc_closes, 9)[-1] or last
        ema21 = compute_ema(calc_closes, 21)[-1] or last
        rsi14 = compute_rsi(calc_closes, 14) or 50.0
        hi20 = max(closes[-21:-1])
        lo20 = min(closes[-21:-1])
        avg_vol = sum(vols[-21:-1]) / max(1, len(vols[-21:-1]))
        rel_vol = round(cur_vol / avg_vol, 2) if avg_vol > 0 else 1.0

        trs = []
        for i in range(max(1, len(closes) - 14), len(closes)):
            tr = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
            trs.append(tr)
        atr = sum(trs) / len(trs) if trs else last * 0.015

        setups = []
        score = 52.0
        direction = "BULLISH"

        if last > hi20:
            setups.append("20D Breakout")
            score += 18
        elif last < lo20:
            setups.append("20D Breakdown")
            score += 15
            direction = "BEARISH"

        if ema9 > ema21:
            setups.append("EMA 9/21 Bullish")
            score += 12
        else:
            if chg_pct < -0.45 and rsi14 < 46:
                direction = "BEARISH"
                setups.append("EMA 9/21 Bearish")
                score += 11

        if rel_vol >= 1.3:
            setups.append(f"Vol Surge {rel_vol}x")
            score += 16
        elif rel_vol >= 1.1:
            setups.append(f"Vol {rel_vol}x")
            score += 6

        if 55 <= rsi14 <= 75 and chg_pct > 0:
            setups.append(f"RSI Momentum ({rsi14:.0f})")
            score += 10
        elif rsi14 < 34:
            setups.append(f"RSI Oversold ({rsi14:.0f})")
            score += 11
        elif rsi14 > 75:
            setups.append(f"RSI Overbought ({rsi14:.0f})")
            score += 8

        if abs(chg_pct) >= 1.2:
            score += min(14, abs(chg_pct) * 3.5)

        if direction == "BULLISH":
            entry = round(last, 2)
            sl = round(max(entry - 1.1 * atr, entry * 0.985), 2)
            risk = max(entry - sl, entry * 0.005)
            t1 = round(entry + 1.8 * risk, 2)
            t2 = round(entry + 2.8 * risk, 2)
        else:
            entry = round(last, 2)
            sl = round(min(entry + 1.1 * atr, entry * 1.015), 2)
            risk = max(sl - entry, entry * 0.005)
            t1 = round(entry - 1.8 * risk, 2)
            t2 = round(entry - 2.8 * risk, 2)

        rr = round(abs(t1 - entry) / max(risk, 0.05), 2)
        final_score = round(min(96.0, score), 1)
        return {
            "symbol": sym,
            "display_symbol": bare_nse_symbol(sym),
            "name": name,
            "sector": sector,
            "direction": direction,
            "price": round(last, 2),
            "price_inr": format_inr(last),
            "change_pct": chg_pct,
            "rsi": round(rsi14, 1),
            "ema9": ema9,
            "ema21": ema21,
            "rel_vol": rel_vol,
            "volume": int(cur_vol),
            "entry": entry,
            "entry_inr": format_inr(entry),
            "stop_loss": sl,
            "stop_loss_inr": format_inr(sl),
            "target1": t1,
            "target1_inr": format_inr(t1),
            "target2": t2,
            "target2_inr": format_inr(t2),
            "reward_risk": rr,
            "setup_pattern": ", ".join(setups[:2]) if setups else "Momentum Watch",
            "setups": setups or ["Momentum Watch"],
            "score": final_score,
            "conviction": final_score,
        }
    except Exception:
        return None


def run_scan_api(symbols=None, mode="daily", min_price=50.0, min_volume=50000, limit=250):
    """Parallel batch scanner across 200+ NSE F&O & NIFTY 500 equities with Angel One live quotes."""
    import yfinance as yf

    now_ist = ist_now()
    full_universe = _build_full_nse_universe(limit=limit)
    universe_map = {s: (n, sec) for s, n, sec in full_universe}

    if symbols and len(symbols) > 10:
        target_list = [(normalize_nse_symbol(s), bare_nse_symbol(s), "NSE") for s in symbols]
    else:
        target_list = list(full_universe)
        if symbols:
            for s in symbols:
                ns = normalize_nse_symbol(s)
                if ns not in universe_map and not ns.startswith("^"):
                    target_list.append((ns, bare_nse_symbol(ns), "NSE"))

    sym_keys = [s for s, _, _ in target_list]
    cache_key = (tuple(sym_keys[:20]), len(sym_keys), mode, limit)
    cached = _SCAN_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < 60.0:
        return cached[1]

    chunks = [sym_keys[i : i + 60] for i in range(0, len(sym_keys), 60)]

    def _dl(chunk):
        return yf.download(chunk, period="3mo", interval="1d", group_by="ticker", progress=False, threads=True)

    frames = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for df in pool.map(_dl, chunks):
            frames.append(df)

    # Overlay Angel One batch live exchange quotes on up to 90 equities when connected
    live_quote_by_sym: dict[str, dict] = {}
    try:
        from brokers import manager as broker_manager
        from brokers.angelone import AngelOneBrokerAdapter, resolve_angel_symbol
        angel = broker_manager.get_adapter("angelone")
        if isinstance(angel, AngelOneBrokerAdapter) and angel.is_configured:
            tok_to_sym: dict[str, str] = {}
            toks: list[str] = []
            for ys in sym_keys[:90]:
                if ys.startswith("^"):
                    continue
                m = resolve_angel_symbol(ys)
                tok = m.get("symboltoken")
                if tok:
                    toks.append(tok)
                    tok_to_sym[tok] = ys
            if toks:
                raw_q = angel.get_batch_quotes({"NSE": toks}, mode="FULL")
                for tok, qitem in raw_q.items():
                    ys = tok_to_sym.get(tok)
                    if ys:
                        live_quote_by_sym[ys] = qitem
    except Exception:
        pass

    results = []
    for chunk, df in zip(chunks, frames):
        for sym in chunk:
            name, sector = universe_map.get(sym, (bare_nse_symbol(sym), "NSE"))
            row = _analyze_stock_df(sym, name, sector, df, live_quote=live_quote_by_sym.get(sym))
            if row and row["price"] >= min_price and row["volume"] >= min_volume:
                results.append(row)

    results.sort(key=lambda x: (x["score"], abs(x["change_pct"])), reverse=True)
    for idx_r, r in enumerate(results, 1):
        r["rank"] = idx_r

    hits = [r for r in results if any(tag != "Momentum Watch" for tag in r["setups"])]
    top_best = results[:15]

    bull_cnt = sum(1 for x in results if x["change_pct"] >= 0)
    bear_cnt = max(0, len(results) - bull_cnt)
    vote = "BULLISH" if bull_cnt >= bear_cnt else "BEARISH"
    conf = int(min(94, max(56, 62 + len(top_best) * 2 + abs(bull_cnt - bear_cnt) // 4)))
    leader = top_best[0] if top_best else {}

    reasoning = [
        f"Parallel-scanned {len(results)} liquid NSE F&O + NIFTY 500 stocks across {len(chunks)} concurrent batches ({len(live_quote_by_sym)} Angel One live overlays).",
        f"Market breadth: {bull_cnt} advancers vs {bear_cnt} decliners ({vote} bias); {len(hits)} actionable technical setups.",
        f"Top Rank #1: {leader.get('display_symbol', 'N/A')} ({leader.get('change_pct', 0):+.2f}%, RelVol {leader.get('rel_vol', 1)}x, Score {leader.get('score', 0)}%) -> {leader.get('setup_pattern', '')}.",
    ]

    res = {
        "skill": "scan",
        "market": "NSE",
        "currency": "INR",
        "timezone": "IST",
        "mode": mode,
        "vote": vote,
        "as_of_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "counts": {
            "requested": len(sym_keys),
            "scanned": len(results),
            "hits": len(hits),
            "advancers": bull_cnt,
            "decliners": bear_cnt,
        },
        "hits": hits[:30],
        "top_best_trades": top_best,
        "top_scanned": results[:30],
        "metrics": {
            "universe_scanned": len(results),
            "setup_hits": len(hits),
            "advancers": bull_cnt,
            "decliners": bear_cnt,
            "top_pick": leader.get("display_symbol"),
            "top_score": leader.get("score"),
        },
        "confidence": conf,
        "reasoning": reasoning,
        "note": NOTE,
    }
    _SCAN_CACHE[cache_key] = (time.time(), res)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Full NSE Universe Scanner (PAAVAN ALGO)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("daily", help="scan full NSE F&O / NIFTY 500 universe")
    p.add_argument("--symbols")
    p.add_argument("--limit", type=int, default=250)
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    syms = [s.strip() for s in a.symbols.split(",") if s.strip()] if getattr(a, "symbols", None) else None
    res = run_scan_api(symbols=syms, limit=getattr(a, "limit", 250))
    if getattr(a, "json", False):
        print(json.dumps(res, indent=2))
    else:
        print("NSE Parallel Scan (%s): %d stocks scanned | Top Best Setups:" % (res["as_of_ist"], res["counts"]["scanned"]))
        for r in res["top_best_trades"][:10]:
            print("  #%-2d %-12s %s (%+.2f%%) | Vol %.2fx | RSI %.1f | %s" % (
                r["rank"], r["display_symbol"], r["price_inr"], r["change_pct"], r["rel_vol"],
                r["rsi"], r["setup_pattern"]
            ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
