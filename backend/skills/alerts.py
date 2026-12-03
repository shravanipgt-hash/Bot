#!/usr/bin/env python3
"""Price Alerts & NSE IST Market Clock for PAAVAN ALGO.

Provides live IST market clock (09:15 - 15:30 IST, NSE Holidays),
live Indian quotes in INR, and alert rule evaluation (stop, target, pct_move, flat_by).
"""

import argparse
import datetime
import json
import os
import sys

from skills.india_market import (
    CALENDAR_YEARS,
    NSE_CLOSE,
    NSE_OPEN,
    bare_nse_symbol,
    format_inr,
    live_quote_yf,
    normalize_nse_symbol,
    parse_now_ist,
    session_nse,
    to_ist,
    trading_day_nse,
)


def market_status_ist(now_utc=None):
    if now_utc is None:
        now_utc = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    local = to_ist(now_utc)
    d = local.date()
    ok, reason = trading_day_nse(d)
    st = {
        "now_ist": local.strftime("%Y-%m-%d %H:%M:%S IST"),
        "clock_ist": local.strftime("%H:%M:%S IST"),
        "date": d.isoformat(),
        "weekday": local.strftime("%A"),
        "calendar_known": d.year in CALENDAR_YEARS,
        "open": False,
        "reason": reason,
        "exchange": "NSE/BSE",
    }
    s = session_nse(d)
    if s:
        o, c = s
        st["opens"] = o.strftime("%H:%M")
        st["closes"] = c.strftime("%H:%M")
        if o <= local.time() < c:
            st["open"] = True
            st["reason"] = "NSE Regular Session"
        elif local.time() < o:
            st["reason"] = "Pre-open / Before 09:15 IST"
        else:
            st["reason"] = "Post-close (closed 15:30 IST)"
    nd = d if (s and local.time() < s[0]) else d + datetime.timedelta(days=1)
    for _ in range(15):
        if session_nse(nd):
            st["next_open"] = "%s 09:15 IST" % nd.isoformat()
            break
        nd += datetime.timedelta(days=1)
    return st


def run_alerts_api(symbols=None, stop=None, target=None):
    st = market_status_ist()
    syms = [normalize_nse_symbol(s) for s in (symbols or ["^NSEI", "^NSEBANK", "NIFTY_FIN_SERVICE.NS"])]
    quotes = []
    alerts = []
    for s in syms:
        try:
            q = live_quote_yf(s)
            quotes.append(q)
            if abs(q["change_pct"]) >= 1.0:
                alerts.append({
                    "id": f"move-{q['display_symbol'].lower().replace(' ', '-')}",
                    "symbol": q["symbol"],
                    "display_symbol": q["display_symbol"],
                    "severity": "info",
                    "message": f"{q['display_symbol']} moved {q['change_pct']:+.2f}% to {format_inr(q['price'])}",
                })
        except Exception:
            pass

    if quotes and stop and target:
        spot = quotes[0]["price"]
        disp = quotes[0]["display_symbol"]
        alerts.append({
            "id": "plan-stop-watch",
            "symbol": quotes[0]["symbol"],
            "display_symbol": disp,
            "severity": "warning" if spot <= stop else "armed",
            "message": f"Stop-Loss Alert armed at {format_inr(stop)} (Spot: {format_inr(spot)})",
        })
        alerts.append({
            "id": "plan-target-watch",
            "symbol": quotes[0]["symbol"],
            "display_symbol": disp,
            "severity": "success" if spot >= target else "armed",
            "message": f"Target Alert armed at {format_inr(target)} (Spot: {format_inr(spot)})",
        })

    alerts.append({
        "id": "nse-flat-by-1520",
        "symbol": "NSE",
        "display_symbol": "NSE MIS",
        "severity": "armed",
        "message": "Intraday Auto Square-Off reminder armed for 15:20 IST (10 min before NSE close)",
    })

    sl_dist_pct = round(((quotes[0]["price"] - stop) / quotes[0]["price"]) * 100, 2) if (quotes and stop) else None
    t1_dist_pct = round(((target - quotes[0]["price"]) / quotes[0]["price"]) * 100, 2) if (quotes and target) else None
    reasoning = [
        f"NSE Clock check: {st['now_ist']} ({'MARKET OPEN' if st['open'] else st['reason']}).",
        f"Monitored {len(quotes)} live NSE quotes; armed {len(alerts)} active alert triggers.",
        f"SL buffer: {sl_dist_pct}% | Target distance: {t1_dist_pct}%." if sl_dist_pct is not None else "15:20 IST flat-by rule active.",
    ]

    return {
        "skill": "alerts",
        "currency": "INR",
        "timezone": "IST",
        "market": st,
        "quotes": quotes,
        "alerts": alerts,
        "metrics": {
            "market_open": st["open"],
            "alerts_armed": len(alerts),
            "sl_distance_pct": sl_dist_pct,
            "target_distance_pct": t1_dist_pct,
        },
        "confidence": 85,
        "reasoning": reasoning,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Alerts & Clock (PAAVAN ALGO)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("clock", help="NSE IST market clock")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("check", help="check quotes & alert rules")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "clock":
        st = market_status_ist()
        print(json.dumps(st, indent=2) if a.json else "%s | NSE %s (%s)" % (st["now_ist"], "OPEN" if st["open"] else "CLOSED", st["reason"]))
        return 0
    res = run_alerts_api(getattr(a, "symbols", None))
    print(json.dumps(res, indent=2) if getattr(a, "json", False) else f"{len(res['alerts'])} NSE alerts active as of {res['market']['now_ist']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
