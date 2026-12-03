#!/usr/bin/env python3
"""Institutional & Insider Flow Tracker for PAAVAN ALGO (NSE India).

Replaces US SEC/House PTR filings with NSE Bulk/Block Deals, FII/DII net
activity (in ₹ Crores), and unusual institutional volume detection on NSE equities.
"""

import argparse
import json
import sys

from skills.india_market import (
    NIFTY50_UNIVERSE,
    bare_nse_symbol,
    format_inr,
    ist_now,
    normalize_nse_symbol,
    nse_api_get,
    yahoo_chart_get,
)


def fetch_fii_dii():
    """Fetch FII/DII daily cash/derivatives net activity from NSE public API."""
    data = nse_api_get("/api/fiidiiTradeReact", timeout=10)
    rows = []
    if isinstance(data, list):
        for item in data:
            rows.append({
                "category": item.get("category") or "",
                "date": item.get("date") or "",
                "buy_value_cr": _num(item.get("buyValue")),
                "sell_value_cr": _num(item.get("sellValue")),
                "net_value_cr": _num(item.get("netValue")),
            })
    return rows


def fetch_bulk_block_deals():
    """Fetch NSE large/bulk/block deals snapshot when reachable."""
    deals = []
    for ep, kind in (
        ("/api/snapshot-capital-market-largedeal", "LARGE_DEAL"),
        ("/api/block-deal", "BLOCK_DEAL"),
    ):
        data = nse_api_get(ep, timeout=10)
        if not data:
            continue
        raw_list = []
        if isinstance(data, dict):
            for key in ("BULK_DEALS_DATA", "BLOCK_DEALS_DATA", "SHORT_SELLING_DATA", "data"):
                if isinstance(data.get(key), list):
                    raw_list.extend(data[key])
        elif isinstance(data, list):
            raw_list = data
        for r in raw_list[:15]:
            sym = r.get("symbol") or r.get("SYMBOL") or ""
            if not sym:
                continue
            deals.append({
                "symbol": normalize_nse_symbol(sym),
                "display_symbol": sym.upper(),
                "deal_type": kind,
                "client": r.get("clientName") or r.get("CLIENT_NAME") or "Institutional Participant",
                "side": r.get("buySell") or r.get("BUY_SELL") or "DEAL",
                "qty": _int(r.get("qty") or r.get("QUANTITY") or r.get("totalTradedVolume")),
                "price": _num(r.get("watp") or r.get("tradePrice") or r.get("lastPrice")),
                "date": r.get("date") or r.get("TIMESTAMP") or ist_now().date().isoformat(),
            })
    return deals


def detect_institutional_volume_spikes(symbols=None):
    """Fallback/supplement: detect unusual institutional volume surges across liquid NSE stocks via live Yahoo charts."""
    check_syms = [normalize_nse_symbol(s) for s in (symbols or [s for s, _, _ in NIFTY50_UNIVERSE[:12]])]
    spikes = []
    for sym in check_syms:
        try:
            doc = yahoo_chart_get(sym, rng="1mo", interval="1d", timeout=10)
            res = (doc.get("chart") or {}).get("result") or []
            if not res:
                continue
            q = ((res[0].get("indicators") or {}).get("quote") or [{}])[0] or {}
            vols = [float(v) for v in (q.get("volume") or []) if v is not None and v > 0]
            closes = [float(c) for c in (q.get("close") or []) if c is not None]
            if len(vols) < 6 or len(closes) < 2:
                continue
            avg_v = sum(vols[:-1]) / len(vols[:-1])
            cur_v = vols[-1]
            vol_x = round(cur_v / avg_v, 2) if avg_v > 0 else 1.0
            chg_pct = round((closes[-1] / closes[-2] - 1) * 100, 2)
            if vol_x >= 1.15:
                spikes.append({
                    "symbol": sym,
                    "display_symbol": bare_nse_symbol(sym),
                    "price": round(closes[-1], 2),
                    "price_inr": format_inr(closes[-1]),
                    "change_pct": chg_pct,
                    "volume": int(cur_v),
                    "avg_volume_20d": int(avg_v),
                    "volume_ratio": vol_x,
                    "flow_bias": "ACCUMULATION" if chg_pct >= 0 else "DISTRIBUTION",
                })
        except Exception:
            continue
    spikes.sort(key=lambda x: x["volume_ratio"], reverse=True)
    return spikes


def _num(x):
    try:
        return round(float(str(x).replace(",", "")), 2)
    except (TypeError, ValueError):
        return None


def _int(x):
    try:
        return int(float(str(x).replace(",", "")))
    except (TypeError, ValueError):
        return None


def run_insiders_api(symbols=None):
    fii_dii = fetch_fii_dii()
    deals = fetch_bulk_block_deals()
    spikes = detect_institutional_volume_spikes(symbols)

    fii_net = None
    dii_net = None
    for r in fii_dii:
        cat = r["category"].upper()
        if "FII" in cat or "FPI" in cat:
            fii_net = r["net_value_cr"]
        elif "DII" in cat:
            dii_net = r["net_value_cr"]

    if fii_net is not None and dii_net is not None:
        net_flow = fii_net + dii_net
        bias = "NET INSTITUTIONAL BUYING" if net_flow > 0 else "NET INSTITUTIONAL SELLING"
    elif spikes:
        acc = sum(1 for s in spikes if s["flow_bias"] == "ACCUMULATION")
        dist = len(spikes) - acc
        bias = "ACCUMULATION" if acc >= dist else "DISTRIBUTION"
    else:
        bias = "NEUTRAL"

    acc_cnt = sum(1 for s in spikes if s["flow_bias"] == "ACCUMULATION")
    dist_cnt = len(spikes) - acc_cnt
    conf = int(min(90, max(55, 65 + abs(acc_cnt - dist_cnt) * 5 + (5 if fii_dii else 0))))
    reasoning = [
        f"Checked NSE FII/DII institutional flows ({len(fii_dii)} records) and {len(deals)} bulk/block deals.",
        f"Detected {len(spikes)} institutional volume spikes (>1.15x 20d avg): {acc_cnt} accumulation vs {dist_cnt} distribution.",
        f"Overall Institutional Flow Bias: {bias}.",
    ]

    return {
        "skill": "insiders",
        "market": "NSE",
        "currency": "INR",
        "timezone": "IST",
        "as_of_ist": ist_now().strftime("%Y-%m-%d %H:%M:%S IST"),
        "institutional_bias": bias,
        "fii_dii": fii_dii,
        "bulk_block_deals": deals,
        "volume_spikes": spikes[:8],
        "metrics": {
            "fii_net_cr": fii_net,
            "dii_net_cr": dii_net,
            "bulk_deals_count": len(deals),
            "volume_spikes_count": len(spikes),
            "institutional_bias": bias,
        },
        "confidence": conf,
        "reasoning": reasoning,
        "source": "NSE India Bulk/Block & FII/DII + Live NSE Volume Analytics",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Bulk/Block Deals & FII/DII Tracker (PAAVAN ALGO)")
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = run_insiders_api(a.symbols)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print("NSE Institutional Flows (%s) | Bias: %s" % (res["as_of_ist"], res["institutional_bias"]))
        for r in res["fii_dii"]:
            print("  %s (%s): Net ₹%s Cr" % (r["category"], r["date"], r["net_value_cr"]))
        for sp in res["volume_spikes"][:5]:
            print("  %-12s %s (%+.2f%%) | Vol %.2fx [%s]" % (
                sp["display_symbol"], sp["price_inr"], sp["change_pct"], sp["volume_ratio"], sp["flow_bias"]
            ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
