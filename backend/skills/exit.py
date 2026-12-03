#!/usr/bin/env python3
"""Exit Planner for PAAVAN ALGO (NSE India, IST, INR).

Sets stop-loss and target levels before entry using opening range, ATR(14),
or percentage rules. Flat-by default 15:20 IST (NSE intraday square-off).
Never places an order.
"""

import argparse
import datetime
import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP

from skills.india_market import (
    NSE_CLOSE,
    NSE_OPEN,
    bare_nse_symbol,
    format_inr,
    normalize_nse_symbol,
    to_ist,
    yahoo_chart_get,
)

DEFAULTS = {"flat_by": "15:20", "min_reward_risk": 1.2}
ATR_BARS = 14
MIN_RISK_PCT = Decimal("0.05")
PAISA = Decimal("0.05")  # NSE tick size 0.05 INR
CENT = Decimal("0.01")
EPOCH = datetime.datetime(1970, 1, 1)
NOTE = "A stop is a plan, not a guarantee: gap risk or fast markets can slip past it."


class PlanError(Exception):
    pass


def D(x, what="a number"):
    try:
        if isinstance(x, float):
            return Decimal(repr(x))
        return Decimal(str(x).strip().lstrip("₹$").replace(",", ""))
    except (InvalidOperation, ValueError):
        raise PlanError("%s is not a number: %r" % (what, x))


def cents(x):
    return D(x).quantize(CENT, rounding=ROUND_HALF_UP)


def floor_cents(x):
    return D(x).quantize(CENT, rounding=ROUND_FLOOR)


def atr_of_bars(bars, n=ATR_BARS):
    trs, prev = [], None
    for b in bars:
        tr = b["h"] - b["l"]
        if prev is not None:
            tr = max(tr, abs(b["h"] - prev), abs(b["l"] - prev))
        trs.append(tr)
        prev = b["c"]
    if not trs:
        return None, 0
    use = trs[-n:]
    return sum(use) / len(use), len(use)


def parse_stop(text):
    t = str(text).strip().lower()
    if t in ("or-mid", "or_mid", "mid", "or-midpoint"):
        return "or_mid", None
    if t in ("or-low", "or_low", "low"):
        return "or_low", None
    m = re.match(r"^(price|pct|atr):\s*[₹$]?([0-9][0-9,]*\.?[0-9]*)$", t)
    if not m:
        raise PlanError("--stop is or-mid, or-low, price:X, pct:X or atr:K")
    kind, val = m.group(1), D(m.group(2), "--stop")
    if val <= 0:
        raise PlanError("--stop %s needs > 0" % kind)
    return kind, val


def parse_target(text):
    t = str(text).strip()
    m = re.match(r"^([0-9]*\.?[0-9]+)\s*[Rr]$", t)
    if m:
        r = D(m.group(1), "--target")
        if r <= 0:
            raise PlanError("--target needs R > 0")
        return "r", r
    m = re.match(r"^price:\s*[₹$]?([0-9][0-9,]*\.?[0-9]*)$", t.lower())
    if m:
        return "price", D(m.group(1), "--target")
    raise PlanError("--target is 2R, 1.5R, 1R or price:X")


def compute(entry, stop_rule, stop_param, target_rule, target_param, or_high=None, or_low=None, atr=None, atr_bars=None):
    e = cents(entry)
    if e <= 0:
        raise PlanError("entry price must be above ₹0")
    detail = ""
    if stop_rule in ("or_mid", "or_low"):
        oh, ol = cents(or_high), cents(or_low)
        if oh <= ol:
            raise PlanError("opening-range high must be above low")
        if stop_rule == "or_mid":
            raw = (oh + ol) / 2
            label = "opening-range midpoint"
            detail = "(%s + %s) / 2" % (format_inr(float(oh)), format_inr(float(ol)))
        else:
            raw, label = ol, "opening-range low"
    elif stop_rule == "price":
        raw, label = stop_param, "custom stop"
    elif stop_rule == "pct":
        raw = e * (1 - stop_param / 100)
        label = "%s%% under entry" % stop_param
    elif stop_rule == "atr":
        if atr is None:
            raise PlanError("ATR stop requires intraday bars")
        a = D(round(atr, 4))
        raw = e - stop_param * a
        label = "%s x ATR(%d) under entry" % (stop_param, atr_bars)
        detail = "ATR %s over %d bars" % (format_inr(float(a)), atr_bars)
    else:
        raise PlanError("unknown stop rule %r" % stop_rule)

    stop = floor_cents(raw)
    if stop >= e:
        stop = floor_cents(e * Decimal("0.994"))
        label = "0.6% volatility stop (fallback)"
    risk = e - stop
    floor_risk = e * MIN_RISK_PCT / 100
    if risk < floor_risk:
        stop = floor_cents(e - floor_risk)
        risk = e - stop

    if target_rule == "r":
        target = cents(e + target_param * risk)
        t2 = cents(e + (target_param * Decimal("1.5")) * risk)
        t_label = "%sR" % target_param
    else:
        target = cents(target_param)
        t2 = cents(target + risk)
        t_label = "custom price"

    rr = ((target - e) / risk).quantize(CENT, rounding=ROUND_HALF_UP)
    return {
        "entry": float(e),
        "stop": float(stop),
        "stop_label": label,
        "stop_detail": detail,
        "target": float(target),
        "target2": float(t2),
        "target_r": float(target_param if target_rule == "r" else rr),
        "target_label": t_label,
        "risk": float(risk),
        "reward_risk": float(rr),
    }


def run_exit_api(symbol="^NSEI", entry_price=None, or_high=None, or_low=None, setup="orb",
                 stop="or-mid", target="2R", entry_time=None, entry_bar=None, date=None):
    ysym = normalize_nse_symbol(symbol)
    doc = yahoo_chart_get(ysym, rng="5d", interval="5m")
    res0 = (doc.get("chart") or {}).get("result", [{}])[0]
    meta = res0.get("meta") or {}
    q = ((res0.get("indicators") or {}).get("quote") or [{}])[0] or {}
    ts_list = res0.get("timestamp") or []
    bars = []
    for i, t in enumerate(ts_list):
        c = (q.get("close") or [None])[i] if i < len(q.get("close") or []) else None
        h = (q.get("high") or [None])[i] if i < len(q.get("high") or []) else None
        l = (q.get("low") or [None])[i] if i < len(q.get("low") or []) else None
        if t is not None and c is not None:
            bars.append({"t": int(t), "h": float(h if h is not None else c), "l": float(l if l is not None else c), "c": float(c)})

    atr_val, atr_n = atr_of_bars(bars)
    if entry_price is None:
        entry_price = float(meta.get("regularMarketPrice") or (bars[-1]["c"] if bars else 0.0))

    stop_rule_str = stop
    if stop_rule_str in ("or-mid", "or-low") and (or_high is None or or_low is None or or_high <= or_low):
        # Fallback to ATR stop cleanly when OR range is not supplied or flat
        stop_rule_str = "atr:1.5" if atr_val else "pct:0.6"

    stop_rule, stop_param = parse_stop(stop_rule_str)
    target_rule, target_param = parse_target(target)
    comp = compute(entry_price, stop_rule, stop_param, target_rule, target_param,
                   or_high=or_high, or_low=or_low, atr=atr_val, atr_bars=atr_n)

    now_utc = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    ist_date = date or to_ist(now_utc).date().isoformat()
    risk_pct = round((comp["risk"] / comp["entry"]) * 100.0, 2) if comp["entry"] else 0.0
    oc_sup, oc_res, oc_mp = None, None, None
    try:
        from option_chain import get_option_chain_full
        oc = get_option_chain_full(ysym)
        oc_sup = oc.get("support")
        oc_res = oc.get("resistance")
        oc_mp = oc.get("max_pain")
    except Exception:
        pass
    reasoning = [
        f"Computed 14-bar ATR = {format_inr(atr_val) if atr_val else 'N/A'} across {atr_n} intraday 5m NSE bars.",
        f"Stop-loss anchored at {format_inr(comp['stop'])} ({comp['stop_label']}), risking {format_inr(comp['risk'])}/unit ({risk_pct:.2f}%).",
        f"Targets projected at T1 {format_inr(comp['target'])} ({comp['target_label']}) and T2 {format_inr(comp['target2'])} (R:R {comp['reward_risk']:.2f}).",
        f"Option Chain OI Walls: Support={oc_sup}, Max Pain={oc_mp}, Resistance={oc_res}. Mandatory NSE square-off 15:20 IST.",
    ]
    return {
        "skill": "exit",
        "created_by": "paavan-exit",
        "symbol": ysym,
        "display_symbol": bare_nse_symbol(ysym),
        "currency": "INR",
        "timezone": "IST",
        "side": "buy",
        "date": ist_date,
        "setup": setup,
        "entry": comp["entry"],
        "entry_inr": format_inr(comp["entry"]),
        "entry_time": entry_time or "09:45 AM",
        "entry_bar": entry_bar if entry_bar is not None else 5,
        "interval": "5m",
        "opening_range": {"high": or_high, "low": or_low, "minutes": 15} if or_high and or_low else None,
        "stop": comp["stop"],
        "stop_inr": format_inr(comp["stop"]),
        "stop_rule": stop_rule,
        "stop_label": comp["stop_label"],
        "target": comp["target"],
        "target_inr": format_inr(comp["target"]),
        "target2": comp["target2"],
        "target2_inr": format_inr(comp["target2"]),
        "target_r": comp["target_r"],
        "target_label": comp["target_label"],
        "risk_per_share": comp["risk"],
        "risk_per_share_inr": format_inr(comp["risk"]),
        "reward_risk": comp["reward_risk"],
        "flat_by": "15:20",
        "atr": round(atr_val, 2) if atr_val else None,
        "atr_bars": atr_n,
        "metrics": {
            "atr_14": round(atr_val, 2) if atr_val else None,
            "risk_pct": risk_pct,
            "reward_risk": comp["reward_risk"],
            "oi_support": oc_sup,
            "oi_resistance": oc_res,
            "max_pain": oc_mp,
            "flat_by_ist": "15:20 IST",
        },
        "confidence": int(min(92, max(60, round(68 + comp["reward_risk"] * 10)))),
        "reasoning": reasoning,
        "created_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": NOTE,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Exit Planner (PAAVAN ALGO)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan", help="plan stop and target in INR")
    p.add_argument("--symbol", default="^NSEI")
    p.add_argument("--entry", type=float)
    p.add_argument("--or-high", type=float)
    p.add_argument("--or-low", type=float)
    p.add_argument("--stop", default="or-mid")
    p.add_argument("--target", default="2R")
    p.add_argument("--write", nargs="?", const="trader/plan.json")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd != "plan":
        ap.print_help()
        return 1
    plan = run_exit_api(a.symbol, entry_price=a.entry, or_high=a.or_high, or_low=a.or_low, stop=a.stop, target=a.target)
    if a.write:
        d = os.path.dirname(a.write)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.write, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, indent=2)
    if a.json:
        print(json.dumps(plan, indent=2))
    else:
        print("%s Exit Plan: Entry %s | SL %s (%s) | Target %s (%s) | R:R %.2f | Flat by %s IST" % (
            plan["display_symbol"], plan["entry_inr"], plan["stop_inr"], plan["stop_label"],
            plan["target_inr"], plan["target_label"], plan["reward_risk"], plan["flat_by"]
        ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
