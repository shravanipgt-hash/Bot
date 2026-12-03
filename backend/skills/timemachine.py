#!/usr/bin/env python3
"""Time Machine for PAAVAN ALGO (NSE India, IST, INR).

Replays a planned NSE day trade before risking capital: 10,000 Monte Carlo
replays of the rest of the NSE session (09:15 to 15:30 IST = 75 five-minute bars)
drawn from the symbol's own recent 60 days of 5m bars, plus a historical backtest
of the same ORB rule.
"""

import argparse
import datetime
import json
import math
import os
import random
import re
import statistics
import sys

from skills.india_market import (
    NSE_CLOSE_MIN,
    NSE_OPEN_MIN,
    NSE_SESSION_BARS,
    bare_nse_symbol,
    format_inr,
    normalize_nse_symbol,
    to_ist,
    yahoo_chart_get,
)

INTERVAL = 300
SESSION_BARS = NSE_SESSION_BARS  # 75 bars (09:15 - 15:30 IST)
OPEN_MIN = NSE_OPEN_MIN          # 555 (09:15)
CLOSE_MIN = NSE_CLOSE_MIN        # 930 (15:30)
MIN_SESSIONS = 15
SAMPLE_PATHS = 120
BAND_PATHS = 2000
BAND_Q = (0.05, 0.25, 0.5, 0.75, 0.95)
HIST_BINS = 24
COIN_FLIP = 0.05
STRONG = 0.15
MANY_NEITHER = 0.40
EPOCH = datetime.datetime(1970, 1, 1)


class TMError(Exception):
    pass


def utc_of(ts):
    return EPOCH + datetime.timedelta(seconds=int(ts))


def clock12(minutes):
    h, m = divmod(minutes, 60)
    return "%d:%02d %s" % (h % 12 or 12, m, "AM" if h < 12 else "PM")


def clock24(minutes):
    return "%02d:%02d" % divmod(minutes, 60)


def parse_bars(result):
    meta = result.get("meta") or {}
    stamps = result.get("timestamp") or []
    q = ((result.get("indicators") or {}).get("quote") or [{}])[0] or {}
    cols = [q.get(k) or [] for k in ("open", "high", "low", "close", "volume")]
    bars = {}
    for i, ts in enumerate(stamps):
        o, h, l, c, v = [col[i] if i < len(col) else None for col in cols]
        if ts is None or None in (o, h, l, c):
            continue
        ts = int(ts)
        if ts % INTERVAL:
            continue
        local = to_ist(utc_of(ts))
        mins = local.hour * 60 + local.minute - OPEN_MIN
        if mins < 0 or mins >= SESSION_BARS * 5:
            continue
        bars[ts] = {
            "date": local.date().isoformat(),
            "slot": mins // 5,
            "start": local.strftime("%H:%M"),
            "o": float(o),
            "h": float(h),
            "l": float(l),
            "c": float(c),
            "v": int(v or 0),
        }
    return meta, [bars[t] for t in sorted(bars)]


def split_sessions(bars):
    days = {}
    for b in bars:
        days.setdefault(b["date"], {})[b["slot"]] = b
    return days


def full_sessions(days, before=None):
    full, short = [], []
    for d in sorted(days):
        if before and d > before:
            continue
        s = days[d]
        if len(s) >= SESSION_BARS - 2:
            # Fill up to 75 slots cleanly if 1-2 bars missed by feed
            seq = []
            last_bar = None
            for idx in range(SESSION_BARS):
                if idx in s:
                    last_bar = s[idx]
                    seq.append(s[idx])
                elif last_bar is not None:
                    c = last_bar["c"]
                    seq.append({"date": d, "slot": idx, "start": clock24(OPEN_MIN + 5 * idx), "o": c, "h": c, "l": c, "c": c, "v": 0})
            if len(seq) == SESSION_BARS:
                full.append((d, seq))
        else:
            short.append({"date": d, "bars": len(s)})
    return full, short


def build_pool(sessions):
    pool = [[] for _ in range(SESSION_BARS)]
    for _, D in sessions:
        for i in range(1, SESSION_BARS):
            pc = D[i - 1]["c"]
            if pc <= 0:
                continue
            pool[i].append((D[i]["o"] / pc, D[i]["h"] / pc, D[i]["l"] / pc, D[i]["c"] / pc))
    return pool


def pct(a, q):
    return a[min(len(a) - 1, int(q * len(a)))]


def simulate(pool, entry, stop, target, k, last, replays=10000, seed=19, window=2):
    risk = entry - stop
    r_target = round((target - entry) / risk, 4)

    def slot(rng, i):
        return i if window == 0 else min(SESSION_BARS - 1, max(1, i + rng.randint(-window, window)))

    rng = random.Random(seed)
    choice = rng.choice
    outcomes, closes, paths = [], [], []
    for n in range(replays):
        p = entry
        outcome = None
        keep = n < SAMPLE_PATHS
        path = [entry]
        for i in range(k + 1, last + 1):
            candidates = pool[slot(rng, i)] or pool[max(1, min(SESSION_BARS - 1, i))]
            if not candidates:
                continue
            o, h, l, c = choice(candidates)
            hi, lo, cl = p * h, p * l, p * c
            if outcome is None:
                if lo <= stop:
                    outcome = "stop"
                elif hi >= target:
                    outcome = "target"
            p = cl
            if keep:
                path.append(round(p, 2))
        outcomes.append(outcome or "close")
        closes.append(p)
        if keep:
            paths.append(path)

    cnt = {x: outcomes.count(x) for x in ("target", "stop", "close")}
    green = sum(1 for o, p in zip(outcomes, closes) if o == "target" or (o == "close" and p > entry))
    Rs = [r_target if o == "target" else -1.0 if o == "stop" else (p - entry) / risk for o, p in zip(outcomes, closes)]
    srt = sorted(closes)

    rng = random.Random(seed)
    choice = rng.choice
    allp = []
    for _ in range(BAND_PATHS):
        p = entry
        path = [entry]
        for i in range(k + 1, last + 1):
            candidates = pool[slot(rng, i)] or pool[max(1, min(SESSION_BARS - 1, i))]
            if candidates:
                _, _, _, c = choice(candidates)
                p = p * c
            path.append(p)
        allp.append(path)
    bands = []
    for j in range(last - k + 1):
        col = sorted(pp[j] for pp in allp)
        bands.append([round(pct(col, q), 2) for q in BAND_Q])

    lo_, hi_ = pct(srt, 0.01), pct(srt, 0.99)
    W = (hi_ - lo_) / HIST_BINS
    bins = [0] * HIST_BINS
    for c in srt:
        b = int((c - lo_) / W) if W > 0 else 0
        if 0 <= b < HIST_BINS:
            bins[b] += 1

    return {
        "replays": replays,
        "seed": seed,
        "window": window,
        "bars_left": last - k,
        "p_target": round(cnt["target"] / replays, 4),
        "p_stop": round(cnt["stop"] / replays, 4),
        "p_neither": round(cnt["close"] / replays, 4),
        "p_green": round(green / replays, 4),
        "median_close": round(pct(srt, 0.5), 2),
        "p5_close": round(pct(srt, 0.05), 2),
        "p95_close": round(pct(srt, 0.95), 2),
        "avg_R": round(statistics.mean(Rs), 3),
        "r_at_target": r_target,
        "bands": bands,
        "sample_paths": paths[:30],
        "hist": {"lo": round(lo_, 2), "hi": round(hi_, 2), "bins": bins},
    }


def history_replay(sessions, or_minutes=15, target_r=2.0, last=72):
    n = or_minutes // 5
    trades = []
    for d, D in sessions:
        oh = max(b["h"] for b in D[:n])
        ol = min(b["l"] for b in D[:n])
        kk = next((i for i in range(n, min(last + 1, len(D))) if D[i]["c"] > oh), None)
        if kk is None:
            continue
        e = round(D[kk]["c"], 2)
        s = round((oh + ol) / 2, 2)
        risk = e - s
        if risk <= 0:
            continue
        t = round(e + target_r * risk, 2)
        oc = None
        for b in D[kk + 1 : last + 1]:
            if b["l"] <= s:
                oc = "stop"
                break
            if b["h"] >= t:
                oc = "target"
                break
        cl = D[min(last, len(D) - 1)]["c"]
        R = target_r if oc == "target" else -1.0 if oc == "stop" else (cl - e) / risk
        trades.append({"date": d, "time": clock12(OPEN_MIN + 5 * (kk + 1)), "entry": e, "stop": s, "target": t,
                       "outcome": oc or "close", "R": round(R, 2)})
    return {
        "sessions": len(sessions),
        "triggered": len(trades),
        "target": sum(1 for x in trades if x["outcome"] == "target"),
        "stop": sum(1 for x in trades if x["outcome"] == "stop"),
        "close": sum(1 for x in trades if x["outcome"] == "close"),
        "green": sum(1 for x in trades if x["R"] > 0),
        "avg_R": round(statistics.mean(x["R"] for x in trades), 3) if trades else None,
        "trades": trades[-10:],
    }


def verdict(mc):
    pt, ps = mc["p_target"], mc["p_stop"]
    if pt + ps <= 0:
        return "No replay hit target or stop before flat-by IST."
    r = mc.get("r_at_target") or 1.0
    share, even = pt / (pt + ps), 1.0 / (1.0 + r)
    d = share - even
    if abs(d) < COIN_FLIP:
        head = "Close to break-even"
    elif abs(d) < STRONG:
        head = "Leans toward the target" if d > 0 else "Leans toward the stop"
    else:
        head = "Strongly toward the target" if d > 0 else "Strongly toward the stop"
    return "%s: target first %.1f%% vs stop first %.1f%% (break-even %.0f%% at %.1fR)." % (
        head, 100 * pt, 100 * ps, 100 * even, r
    )


def run_timemachine_api(symbol="^NSEI", entry=None, stop=None, target=None, entry_bar=6, replays=10000, seed=19):
    ysym = normalize_nse_symbol(symbol)
    doc = yahoo_chart_get(ysym, rng="60d", interval="5m")
    res0 = (doc.get("chart") or {}).get("result", [{}])[0]
    meta, bars = parse_bars(res0)
    if not bars:
        raise TMError("No 5m NSE bars available for %s" % ysym)
    days = split_sessions(bars)
    sessions, short = full_sessions(days)
    if len(sessions) < MIN_SESSIONS:
        # Use all days with >= 50 bars as fallback if holiday-heavy window
        sessions = [(d, [days[d][k] for k in sorted(days[d])]) for d in sorted(days) if len(days[d]) >= 50]
    if not sessions:
        raise TMError("Insufficient NSE 5m sessions for %s" % ysym)

    pool = build_pool(sessions)
    if entry is None:
        entry = float(meta.get("regularMarketPrice") or bars[-1]["c"])
    if stop is None:
        stop = round(entry * 0.994, 2)
    if target is None:
        target = round(entry + 2.0 * (entry - stop), 2)

    k = max(2, min(int(entry_bar or 6), SESSION_BARS - 10))
    last = SESSION_BARS - 2  # 15:20 IST flat-by bar
    mc = simulate(pool, float(entry), float(stop), float(target), k, last, replays=replays, seed=seed)
    mc["until"] = "15:20"
    mc["pool_sessions"] = len(sessions)
    mc["pool_from"] = sessions[0][0]
    mc["pool_to"] = sessions[-1][0]
    hist = history_replay(sessions, or_minutes=15, target_r=mc["r_at_target"], last=last)
    v_str = verdict(mc)
    tm_conf = int(min(94, max(50, round(50 + mc["p_green"] * 42))))
    reasoning = [
        f"Built empirical intraday return pool from {len(sessions)} full NSE 5m sessions ({sessions[0][0]} to {sessions[-1][0]}).",
        f"Executed {replays:,} Monte Carlo replays (seed {seed}) from entry {format_inr(float(entry))} to 15:20 IST: target first {mc['p_target']*100:.1f}%, stop first {mc['p_stop']*100:.1f}%, green close {mc['p_green']*100:.1f}%.",
        f"Historical ORB rule backtest fired {hist['triggered']} times across {hist['sessions']} sessions (avg R: {hist['avg_R']}).",
        f"Verdict: {v_str}",
    ]

    return {
        "skill": "timemachine",
        "symbol": ysym,
        "display_symbol": bare_nse_symbol(ysym),
        "currency": "INR",
        "timezone": "IST",
        "entry": round(float(entry), 2),
        "entry_inr": format_inr(float(entry)),
        "stop": round(float(stop), 2),
        "stop_inr": format_inr(float(stop)),
        "target": round(float(target), 2),
        "target_inr": format_inr(float(target)),
        "mc": mc,
        "history": hist,
        "verdict": v_str,
        "metrics": {
            "replays": replays,
            "pool_sessions": len(sessions),
            "p_target_pct": round(mc["p_target"] * 100, 1),
            "p_stop_pct": round(mc["p_stop"] * 100, 1),
            "p_green_pct": round(mc["p_green"] * 100, 1),
            "avg_R": mc["avg_R"],
            "median_close_inr": format_inr(mc["median_close"]),
        },
        "confidence": tm_conf,
        "reasoning": reasoning,
        "note": "Monte Carlo simulation built from %s's own last %d NSE sessions (09:15-15:30 IST). Not financial advice." % (
            bare_nse_symbol(ysym), len(sessions)
        ),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Time Machine (PAAVAN ALGO)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="run 10,000 Monte Carlo replays")
    p.add_argument("--symbol", default="^NSEI")
    p.add_argument("--entry", type=float)
    p.add_argument("--stop", type=float)
    p.add_argument("--target", type=float)
    p.add_argument("--replays", type=int, default=10000)
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--write", nargs="?", const="trader/timemachine.json")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd != "run":
        ap.print_help()
        return 1
    res = run_timemachine_api(a.symbol, entry=a.entry, stop=a.stop, target=a.target, replays=a.replays, seed=a.seed)
    if a.write:
        d = os.path.dirname(a.write)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.write, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=2)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print("%s TimeMachine (%d replays): Target %.1f%% | Stop %.1f%% | Green %.1f%% | Median %s" % (
            res["display_symbol"], res["mc"]["replays"], 100 * res["mc"]["p_target"],
            100 * res["mc"]["p_stop"], 100 * res["mc"]["p_green"], format_inr(res["mc"]["median_close"])
        ))
        print("Verdict:", res["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
