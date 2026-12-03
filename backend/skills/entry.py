#!/usr/bin/env python3
"""Entry Timer for PAAVAN ALGO (NSE India, IST, INR).

Watches a setup bar by bar (09:15 - 15:30 IST) and reports opening-range breakout
(ORB) or price-level triggers on 5m / 1m bars. Never places an order.
"""

import argparse
import datetime
import json
import os
import re
import sys

from skills.india_market import (
    CALENDAR_YEARS,
    NSE_CLOSE,
    NSE_OPEN,
    bare_nse_symbol,
    compute_atr,
    compute_ema,
    compute_rsi,
    compute_vwap,
    format_inr,
    ist_to_utc,
    normalize_nse_symbol,
    parse_now_ist,
    session_nse,
    to_ist,
    trading_day_nse,
    yahoo_chart_get,
)

INTERVALS = {"1m": 60, "5m": 300}
DEFAULTS = {"no_entries_before": "09:30", "no_entries_after": "15:00"}
EPOCH = datetime.datetime(1970, 1, 1)


class EntryError(Exception):
    pass


def utc_of(ts):
    return EPOCH + datetime.timedelta(seconds=int(ts))


def parse_hhmm(text, what):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(text))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise EntryError("%s wants an IST time like 15:00, not %r" % (what, text))
    return datetime.time(int(m.group(1)), int(m.group(2)))


def hm(t):
    return "%02d:%02d" % (t.hour, t.minute)


def ampm(t):
    h = t.hour % 12 or 12
    return "%d:%02d %s" % (h, t.minute, "AM" if t.hour < 12 else "PM")


def parse_chart(doc, sym):
    try:
        res = doc["chart"]["result"]
    except (KeyError, TypeError):
        raise EntryError("Yahoo returned something unexpected for %s" % sym)
    if not res:
        err = (doc.get("chart") or {}).get("error") or {}
        raise EntryError("Yahoo has no data for %s: %s" % (sym, err.get("description") or "unknown ticker"))
    r = res[0] or {}
    meta = r.get("meta") or {}
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0] or {}

    def at(key, i):
        arr = q.get(key) or []
        return arr[i] if i < len(arr) else None

    bars = []
    for i, t in enumerate(r.get("timestamp") or []):
        c = at("close", i)
        if t is None or c is None:
            continue
        o, h, lo = at("open", i), at("high", i), at("low", i)
        bars.append({
            "t": int(t),
            "o": float(c if o is None else o),
            "h": float(c if h is None else h),
            "l": float(c if lo is None else lo),
            "c": float(c),
            "v": int(at("volume", i) or 0),
        })
    return {
        "symbol": str(meta.get("symbol") or sym).upper(),
        "meta": meta,
        "bars": bars,
        "prev_close": meta.get("previousClose") or meta.get("chartPreviousClose"),
        "data_time": meta.get("regularMarketTime"),
    }


def evaluate(chart, now_utc=None, setup="orb", or_minutes=15, interval="5m", level=None, min_volume_x=None, cfg=None):
    cfg = cfg or dict(DEFAULTS)
    step = INTERVALS[interval]
    n_or = or_minutes * 60 // step
    if now_utc is None:
        now_utc = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)

    local = to_ist(now_utc)
    # Find bars grouped by IST trading day; if today has no bars (holiday/weekend/pre-open), pick latest session in chart
    by_day = {}
    for b in chart["bars"]:
        if b["t"] % step:
            continue
        ist = to_ist(utc_of(b["t"]))
        if not (NSE_OPEN <= ist.time() < NSE_CLOSE):
            continue
        by_day.setdefault(ist.date(), []).append((ist, b))

    day = local.date()
    session_source = "live_today"
    if day not in by_day and by_day:
        day = max(by_day.keys())
        session_source = "latest_session"
        local = datetime.datetime.combine(day, NSE_CLOSE)

    open_dt = datetime.datetime.combine(day, NSE_OPEN)
    close_dt = datetime.datetime.combine(day, NSE_CLOSE)
    before = datetime.datetime.combine(day, parse_hhmm(cfg["no_entries_before"], "no_entries_before"))
    cutoff = datetime.datetime.combine(day, parse_hhmm(cfg["no_entries_after"], "no_entries_after"))
    or_end = open_dt + datetime.timedelta(minutes=or_minutes)

    by_slot = {}
    for ist, b in by_day.get(day, []):
        slot = int((ist - open_dt).total_seconds()) // step
        if slot >= 0:
            by_slot[slot] = dict(b, ist=ist, end=ist + datetime.timedelta(seconds=step), slot=slot)

    bars = [by_slot[k] for k in sorted(by_slot)]
    or_bars = [b for b in bars if b["slot"] < n_or]
    avg_vol = (sum(b["v"] for b in or_bars) / float(len(or_bars))) if or_bars else None

    opening_range = None
    if or_bars:
        opening_range = {
            "high": round(max(b["h"] for b in or_bars), 2),
            "low": round(min(b["l"] for b in or_bars), 2),
            "minutes": or_minutes,
            "bars": len(or_bars),
            "of": n_or,
            "complete": len(or_bars) >= n_or,
            "avg_volume": int(round(avg_vol)) if avg_vol is not None else 0,
        }

    res = {
        "skill": "entry",
        "symbol": chart["symbol"],
        "display_symbol": bare_nse_symbol(chart["symbol"]),
        "currency": "INR",
        "timezone": "IST",
        "setup": setup,
        "side": "buy",
        "date": day.isoformat(),
        "session_source": session_source,
        "interval": interval,
        "or_minutes": or_minutes,
        "now_ist": local.strftime("%Y-%m-%d %H:%M:%S IST"),
        "opens": hm(NSE_OPEN),
        "closes": hm(NSE_CLOSE),
        "no_entries_before": hm(before.time()),
        "no_entries_after": hm(cutoff.time()),
        "status": "waiting",
        "phase": "open" if local < close_dt else "after-close",
        "reason": "",
        "opening_range": opening_range,
        "level": None,
        "trigger": None,
        "last": None,
        "prev_close": chart.get("prev_close"),
        "bars_closed": len(bars),
        "calendar_known": day.year in CALENDAR_YEARS,
    }

    if not bars:
        res.update(status="no-data", reason="No NSE intraday bars available for %s" % day.isoformat())
        return res

    if setup == "orb":
        if not or_bars:
            res.update(status="no-data", reason="Opening range bars not available yet")
            return res
        lvl = max(b["h"] for b in or_bars)
    else:
        lvl = float(level or bars[-1]["c"])
    res["level"] = round(lvl, 2)

    first_slot = n_or if setup == "orb" else 0
    trig = None
    for b in bars:
        if b["slot"] < first_slot or b["end"] < before or b["end"] > cutoff:
            continue
        if b["c"] > lvl:
            vx = (b["v"] / avg_vol) if avg_vol else None
            if min_volume_x and (vx is None or vx < min_volume_x):
                continue
            trig = b
            break

    last = bars[-1]
    res["last"] = {
        "bar_start": hm(last["ist"]),
        "close": round(last["c"], 2),
        "close_inr": format_inr(last["c"]),
        "vs_level_pct": round(100.0 * (last["c"] / lvl - 1), 2) if lvl else 0.0,
        "slot": last["slot"],
    }

    if trig:
        vx = (trig["v"] / avg_vol) if avg_vol else None
        res.update(
            status="triggered",
            reason="Bar %s IST closed above %s %s" % (
                hm(trig["ist"]),
                "OR high" if setup == "orb" else "level",
                format_inr(lvl),
            ),
        )
        res["trigger"] = {
            "time": ampm(trig["end"]),
            "close_time": hm(trig["end"]),
            "bar_start": hm(trig["ist"]),
            "bar_index": trig["slot"],
            "price": round(trig["c"], 2),
            "price_inr": format_inr(trig["c"]),
            "volume": trig["v"],
            "volume_x": round(vx, 2) if vx is not None else None,
            "pct_over": round(100.0 * (trig["c"] / lvl - 1), 2),
        }
    else:
        gap = lvl - last["c"]
        res["status"] = "waiting" if local < cutoff else "expired"
        res["reason"] = "Last close %s (%s IST), %s %s %s (%+.2f%%)" % (
            format_inr(last["c"]),
            hm(last["ist"]),
            format_inr(abs(gap)),
            "below" if gap >= 0 else "above",
            "OR high" if setup == "orb" else "level",
            100.0 * (last["c"] / lvl - 1) if lvl else 0.0,
        )

    # Quantitative intraday indicators (EMA9, EMA21, RSI14, ATR14, VWAP)
    closes = [b["c"] for b in bars]
    ema9_list = compute_ema(closes, 9)
    ema21_list = compute_ema(closes, 21)
    ema9 = ema9_list[-1] if ema9_list else None
    ema21 = ema21_list[-1] if ema21_list else None
    rsi14 = compute_rsi(closes, 14)
    atr14 = compute_atr(bars, 14)
    vwap = compute_vwap(bars)
    above_vwap = bool(vwap and last["c"] >= vwap)
    ema_bullish = bool(ema9 and ema21 and ema9 >= ema21)
    # Integrate live Option Chain PCR & Max Pain context
    oc_pcr, oc_max_pain, oc_res, oc_sup = None, None, None, None
    try:
        from option_chain import get_option_chain_full
        oc = get_option_chain_full(res["symbol"])
        oc_pcr = oc.get("pcr")
        oc_max_pain = oc.get("max_pain")
        oc_res = oc.get("resistance")
        oc_sup = oc.get("support")
    except Exception:
        pass

    pcr_bullish = (oc_pcr is None) or (oc_pcr >= 0.85)
    vote = "BULLISH" if (ema_bullish and (above_vwap or pcr_bullish)) else ("BEARISH" if not ema_bullish and not above_vwap else "NEUTRAL")
    conf = 62 + (14 if trig else 0) + (8 if ema_bullish else 0) + (6 if above_vwap else 0) + (4 if (oc_pcr and oc_pcr >= 1.0) else 0)
    res["vote"] = vote
    res["metrics"] = {
        "ema9": ema9,
        "ema21": ema21,
        "rsi14": rsi14,
        "atr14": atr14,
        "vwap": vwap,
        "above_vwap": above_vwap,
        "ema_trend": "BULLISH" if ema_bullish else "BEARISH",
        "option_pcr": oc_pcr,
        "max_pain": oc_max_pain,
        "oi_resistance": oc_res,
        "oi_support": oc_sup,
    }
    res["confidence"] = int(min(94, max(45, conf)))
    res["reasoning"] = [
        f"Evaluated {len(bars)} closed 5m NSE bars for {res['display_symbol']} ({res['date']}).",
        f"15m Opening Range: {format_inr(opening_range['low'])} - {format_inr(opening_range['high'])}" if opening_range else "Opening range not formed.",
        f"Intraday indicators: EMA9={ema9}, EMA21={ema21} ({'BULLISH' if ema_bullish else 'BEARISH'}), RSI14={rsi14}, VWAP={vwap}, ATR14={atr14}.",
        f"Option Chain context: PCR={oc_pcr}, Max Pain={oc_max_pain}, Support={oc_sup}, Resistance={oc_res} -> Vote: {vote}.",
        f"Trigger status: {res['status'].upper()} — {res['reason']}.",
    ]
    return res


def run_entry_api(symbol="^NSEI", setup="orb", or_minutes=15, interval="5m", level=None, cfg=None):
    ysym = normalize_nse_symbol(symbol)
    doc = yahoo_chart_get(ysym, rng="5d", interval=interval)
    chart = parse_chart(doc, ysym)
    return evaluate(chart, setup=setup, or_minutes=or_minutes, interval=interval, level=level, cfg=cfg)


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Entry Timer (PAAVAN ALGO)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("check", help="check entry setup")
    p.add_argument("symbol", default="^NSEI", nargs="?")
    p.add_argument("--setup", default="orb", choices=["orb", "level"])
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--interval", default="5m", choices=["1m", "5m"])
    p.add_argument("--level", type=float)
    p.add_argument("--write", nargs="?", const="trader/entry.json")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd != "check":
        ap.print_help()
        return 1
    res = run_entry_api(a.symbol, setup=a.setup, or_minutes=a.or_minutes, interval=a.interval, level=a.level)
    if a.write:
        d = os.path.dirname(a.write)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.write, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=2)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print("%s [%s] %s - %s" % (res["display_symbol"], res["status"].upper(), res["date"], res["reason"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
