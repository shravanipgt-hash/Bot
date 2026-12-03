#!/usr/bin/env python3
"""Earnings & Fundamentals Analyst for PAAVAN ALGO (NSE India, INR).

Pulls quarterly revenue, net profit, margins, PE/PB, and YoY growth for
Indian NSE stocks via yfinance (values in ₹ Crores, EPS in ₹). For index
symbols (^NSEI, ^NSEBANK), aggregates heavyweight constituents.
"""

import argparse
import json
import sys

from skills.india_market import bare_nse_symbol, format_inr, normalize_nse_symbol


def _to_crores(val):
    if val is None:
        return None
    try:
        v = float(val)
        if v != v:  # NaN
            return None
        return round(v / 1e7, 2)  # 1 Crore = 10,000,000 INR
    except (TypeError, ValueError):
        return None


def _safe_float(val):
    try:
        v = float(val)
        return None if v != v else round(v, 2)
    except (TypeError, ValueError):
        return None


def analyse_nse_equity(sym):
    import yfinance as yf

    ysym = normalize_nse_symbol(sym)
    # If index, pick bellwether constituent for fundamental proxy + note it
    proxy_note = None
    target_sym = ysym
    if ysym == "^NSEI":
        target_sym = "RELIANCE.NS"
        proxy_note = "Index proxy: analyzing NIFTY 50 heavyweight RELIANCE.NS & index valuation"
    elif ysym == "^NSEBANK":
        target_sym = "HDFCBANK.NS"
        proxy_note = "Index proxy: analyzing BANKNIFTY heavyweight HDFCBANK.NS"
    elif ysym in ("NIFTY_FIN_SERVICE.NS", "^CNXFIN"):
        target_sym = "BAJFINANCE.NS"
        proxy_note = "Index proxy: analyzing FINNIFTY heavyweight BAJFINANCE.NS"

    t = yf.Ticker(target_sym)
    info = {}
    try:
        info = t.info or {}
    except Exception:
        info = {}

    rows = []
    try:
        qf = t.quarterly_financials
        if qf is not None and not qf.empty:
            cols = list(qf.columns)[:4]
            for idx_col in cols:
                rev = None
                for k in ("Total Revenue", "Operating Revenue", "TotalRevenue"):
                    if k in qf.index:
                        rev = _to_crores(qf.loc[k, idx_col])
                        break
                ni = None
                for k in ("Net Income", "Net Income Common Stockholders", "NetIncome"):
                    if k in qf.index:
                        ni = _to_crores(qf.loc[k, idx_col])
                        break
                ebit = None
                for k in ("Operating Income", "EBIT", "OperatingIncome"):
                    if k in qf.index:
                        ebit = _to_crores(qf.loc[k, idx_col])
                        break
                op_margin = round((ebit / rev) * 100, 1) if (ebit is not None and rev) else None
                net_margin = round((ni / rev) * 100, 1) if (ni is not None and rev) else None
                rows.append({
                    "period_end": str(idx_col)[:10],
                    "revenue_cr": rev,
                    "operating_income_cr": ebit,
                    "net_profit_cr": ni,
                    "operating_margin_pct": op_margin,
                    "net_margin_pct": net_margin,
                })
    except Exception:
        pass

    rev_growth = _safe_float((info.get("revenueGrowth") or 0) * 100) if info.get("revenueGrowth") is not None else None
    earn_growth = _safe_float((info.get("earningsGrowth") or 0) * 100) if info.get("earningsGrowth") is not None else None
    mcap_cr = _to_crores(info.get("marketCap"))
    pe = _safe_float(info.get("trailingPE"))
    eps = _safe_float(info.get("trailingEps"))
    roe = _safe_float((info.get("returnOnEquity") or 0) * 100) if info.get("returnOnEquity") is not None else None

    changes = []
    if rows:
        cur = rows[0]
        changes.append(
            f"Latest quarter ({cur['period_end']}): Revenue ₹{cur['revenue_cr']:,.1f} Cr, "
            f"Net Profit ₹{cur['net_profit_cr']:,.1f} Cr" if cur.get("revenue_cr") and cur.get("net_profit_cr")
            else f"Latest quarter ({cur['period_end']}) reported."
        )
        if cur.get("net_margin_pct") is not None:
            changes.append(f"Net Profit Margin: {cur['net_margin_pct']}%")
    if rev_growth is not None:
        changes.append(f"Revenue Growth (YoY): {rev_growth:+.1f}%")
    if pe is not None:
        changes.append(f"Trailing P/E: {pe}x | Trailing EPS: {format_inr(eps) if eps else 'N/A'}")

    fund_score = 72
    if rev_growth is not None and rev_growth > 8:
        fund_score += 8
    if roe is not None and roe > 14:
        fund_score += 6
    if pe is not None and pe > 45:
        fund_score -= 6

    return {
        "skill": "analyst",
        "symbol": ysym,
        "analyzed_symbol": target_sym,
        "display_symbol": bare_nse_symbol(target_sym),
        "company_name": info.get("longName") or info.get("shortName") or bare_nse_symbol(target_sym),
        "sector": info.get("sector") or "Indian Equities",
        "currency": "INR",
        "unit": "INR Crores",
        "market_cap_cr": mcap_cr,
        "trailing_pe": pe,
        "trailing_eps_inr": eps,
        "roe_pct": roe,
        "revenue_growth_yoy": rev_growth,
        "earnings_growth_yoy": earn_growth,
        "quarters": rows,
        "changes": changes,
        "metrics": {
            "market_cap_cr": mcap_cr,
            "trailing_pe": pe,
            "trailing_eps_inr": eps,
            "roe_pct": roe,
            "revenue_growth_yoy": rev_growth,
        },
        "confidence": int(min(92, max(52, fund_score))),
        "reasoning": changes or [f"Analyzed fundamentals for {bare_nse_symbol(target_sym)} in INR Crores."],
        "proxy_note": proxy_note,
        "source": "NSE / Yahoo Finance Fundamentals",
    }


def run_analyst_api(symbol="^NSEI"):
    return analyse_nse_equity(symbol)


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Earnings & Fundamentals Analyst (PAAVAN ALGO)")
    ap.add_argument("symbol", nargs="?", default="RELIANCE.NS")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = run_analyst_api(a.symbol)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print("%s (%s) | MCap: ₹%s Cr | P/E: %s" % (
            res["company_name"], res["display_symbol"], res["market_cap_cr"], res["trailing_pe"]
        ))
        for c in res["changes"]:
            print("  -", c)
    return 0


if __name__ == "__main__":
    sys.exit(main())
