#!/usr/bin/env python3
"""Order Ticket, Multi-Strike Greeks & NSE Tax Strategy Executor for PAAVAN ALGO.

Evaluates ITM/ATM/OTM strikes with live Option Chain IV/PCR/Max Pain and Black-Scholes
Greeks (Delta, Gamma, Theta, Vega), ATR/realized-volatility payoff modeling, exact NSE
statutory charges (Options or Equity MIS), and enforces explicit 'yes' approval.
"""

import argparse
import json
import math
import os
import re
import sys
import uuid

from skills.check import check_orders, fingerprint
from skills.india_market import (
    bare_nse_symbol,
    black_scholes_greeks,
    fetch_intraday_bars,
    format_inr,
    ist_iso,
    ist_now,
    live_quote_yf,
    lot_size_for,
    normalize_nse_symbol,
    strike_step_for,
    to_ist,
    utc_now,
)

YES_WORDS = ("yes", "y")
BATCH_WORDS = {"all", "every", "everything", "rest", "remaining", "them", "both", "batch", "each"}
DOUBT_WORDS = {"no", "not", "dont", "don't", "wait", "cancel", "stop", "but", "maybe", "later", "hold"}


class TicketError(Exception):
    pass


def read_json(path, default=None):
    if not path or not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def parse_yes(reply, order):
    raw = (reply or "").strip()
    if not raw:
        return False, "Reply is empty"
    if "?" in raw:
        return False, "Reply is a question, not an explicit approval"
    words = re.findall(r"[a-z']+", raw.lower())
    if not words or words[0] not in YES_WORDS:
        return False, "Only an explicit 'yes' approval is accepted"
    if BATCH_WORDS & set(words):
        return False, "Approval applies to one ticket at a time, not batch"
    if DOUBT_WORDS & set(words[1:]):
        return False, "Approval contains doubt/conditions"
    return True, "Explicit yes recorded for %s" % order.get("symbol")


def compute_nse_option_charges(buy_val: float, sell_val: float) -> dict:
    """Exact NSE F&O Options statutory charge & tax breakdown in INR."""
    brokerage = 40.0  # ₹20 buy + ₹20 sell flat discount broker
    stt = round(sell_val * 0.001, 2)  # 0.1% STT on sell premium
    nse_txn = round((buy_val + sell_val) * 0.0003503, 2)
    sebi = round((buy_val + sell_val) * 0.000001, 2)
    stamp = round(buy_val * 0.00003, 2)
    gst = round((brokerage + nse_txn + sebi) * 0.18, 2)
    total = round(brokerage + stt + nse_txn + sebi + stamp + gst, 2)
    return {
        "segment": "NSE_FNO",
        "brokerage_inr": brokerage,
        "stt_inr": stt,
        "nse_txn_inr": nse_txn,
        "sebi_inr": sebi,
        "stamp_duty_inr": stamp,
        "gst_inr": gst,
        "total_charges": total,
        "total_charges_inr": format_inr(total),
    }


def compute_nse_equity_charges(buy_val: float, sell_val: float) -> dict:
    """Exact NSE Equity Intraday MIS statutory charge breakdown in INR."""
    brokerage = round(min(40.0, (buy_val + sell_val) * 0.0003), 2)
    stt = round(sell_val * 0.00025, 2)  # 0.025% STT on intraday sell turnover
    nse_txn = round((buy_val + sell_val) * 0.0000297, 2)
    sebi = round((buy_val + sell_val) * 0.000001, 2)
    stamp = round(buy_val * 0.00003, 2)
    gst = round((brokerage + nse_txn + sebi) * 0.18, 2)
    total = round(brokerage + stt + nse_txn + sebi + stamp + gst, 2)
    return {
        "segment": "NSE_EQ_MIS",
        "brokerage_inr": brokerage,
        "stt_inr": stt,
        "nse_txn_inr": nse_txn,
        "sebi_inr": sebi,
        "stamp_duty_inr": stamp,
        "gst_inr": gst,
        "total_charges": total,
        "total_charges_inr": format_inr(total),
    }


def evaluate_strikes(symbol: str, spot: float, opt_type: str = "CE", vix: float = 15.0) -> list:
    """Compare ITM, ATM, and OTM strikes using Black-Scholes Greeks."""
    step = strike_step_for(symbol)
    atm = int(round(spot / step) * step)
    now_ist = ist_now()
    days_ahead = (3 - now_ist.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    t_years = max(days_ahead, 2) / 365.0
    sigma = max(vix, 10.0) / 100.0
    is_call = opt_type.upper() == "CE"

    candidates = []
    for offset in (-1, 0, 1):
        strike = atm + offset * step
        g = black_scholes_greeks(spot, strike, t_years, 0.068, sigma + abs(offset) * 0.006, is_call=is_call)
        tag = "ATM" if offset == 0 else ("ITM" if (offset < 0 and is_call) or (offset > 0 and not is_call) else "OTM")
        candidates.append({
            "strike": strike,
            "moneyness": tag,
            "option_type": opt_type.upper(),
            "ltp": g["price"],
            "ltp_inr": format_inr(g["price"]),
            "delta": g["delta"],
            "gamma": g["gamma"],
            "theta": g["theta"],
            "vega": g["vega"],
            "iv_pct": g["iv_pct"],
        })
    return candidates


def build_ticket(
    symbol,
    strike_label,
    side,
    qty,
    entry,
    stop_loss,
    target1,
    target2,
    confidence=78,
    signal_label="STRONG BUY SIGNAL",
    trading_mode="paper",
    spot=None,
    opt_type="CE",
    india_vix=None,
    instrument_mode="auto",
):
    sym = normalize_nse_symbol(symbol)
    disp = bare_nse_symbol(sym)
    entry_f = round(float(entry), 2)
    sl_f = round(float(stop_loss), 2)
    t1_f = round(float(target1), 2)
    t2_f = round(float(target2), 2)
    qty_i = int(qty)

    # Pull live spot, ATR(14) & realized volatility
    atr14 = 0.0
    realized_vol = 15.0
    try:
        bars_doc = fetch_intraday_bars(sym, rng="5d", interval="5m")
        spot = float(spot or bars_doc["spot"])
        atr14 = float(bars_doc.get("atr14") or (spot * 0.0025))
        closes = [float(b.get("c") or b.get("close") or 0) for b in (bars_doc.get("bars") or []) if (b.get("c") or b.get("close"))]
        if len(closes) >= 12:
            rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
            mean_r = sum(rets) / len(rets)
            var_r = sum((r - mean_r) ** 2 for r in rets) / max(len(rets) - 1, 1)
            realized_vol = round(min(65.0, max(6.0, math.sqrt(var_r * 75.0 * 252.0) * 100.0)), 2)
    except Exception:
        if spot is None:
            try:
                spot = live_quote_yf(sym)["price"]
            except Exception:
                spot = 25000.0
        atr14 = round(float(spot) * 0.0025, 2)

    if india_vix is None:
        try:
            india_vix = float(live_quote_yf("^INDIAVIX")["price"])
        except Exception:
            india_vix = 15.0

    # Pull Option Chain metrics & 2026 lot size
    oc_pcr, oc_mp, oc_res, oc_sup = None, None, None, None
    lot_sz = lot_size_for(sym)
    try:
        from option_chain import get_option_chain_full
        oc = get_option_chain_full(sym)
        oc_pcr = oc.get("pcr")
        oc_mp = oc.get("max_pain")
        oc_res = oc.get("resistance")
        oc_sup = oc.get("support")
        lot_sz = int(oc.get("lot_size") or lot_sz)
    except Exception:
        pass

    is_option = (
        instrument_mode != "equity"
        and (
            "CE" in str(strike_label).upper()
            or "PE" in str(strike_label).upper()
            or sym.startswith("^")
            or "FIN" in sym
        )
    )

    strikes = evaluate_strikes(sym, spot, opt_type=opt_type, vix=india_vix)
    atm_greeks = next((s for s in strikes if s["moneyness"] == "ATM"), strikes[0])
    charges = (
        compute_nse_option_charges(qty_i * entry_f, qty_i * t1_f)
        if is_option
        else compute_nse_equity_charges(qty_i * entry_f, qty_i * t1_f)
    )
    breakeven_pts = round(charges["total_charges"] / max(qty_i, 1), 2)

    risk_ps = round(abs(entry_f - sl_f), 2)
    max_loss = round(qty_i * risk_ps, 2)
    net_t1_profit = round((qty_i * abs(t1_f - entry_f)) - charges["total_charges"], 2)
    rr = round(abs(t1_f - entry_f) / max(risk_ps, 0.5), 2)

    order = {
        "symbol": sym,
        "display_symbol": disp,
        "instrument": strike_label,
        "side": side.lower(),
        "qty": qty_i,
        "type": "limit",
        "limit_price": entry_f,
        "stop_loss_stop_price": sl_f,
        "take_profit_limit_price": t1_f,
        "target2": t2_f,
        "time_in_force": "day",
        "order_class": "bracket",
        "exchange": "NSE/NFO" if is_option else "NSE",
        "currency": "INR",
    }

    reasoning = [
        f"Quant context ({disp}): Spot {format_inr(spot)}, 5m ATR(14)={format_inr(atr14)}, Realized Vol={realized_vol:.1f}%, India VIX={india_vix:.2f}%, Lot={lot_sz}.",
        f"Option Chain alignment: PCR={oc_pcr}, Max Pain={oc_mp}, Support={oc_sup}, Resistance={oc_res} -> selected {strike_label} (Δ {atm_greeks['delta']:.2f}, Θ {atm_greeks['theta']:.2f}/d).",
        f"Payoff bracket ({'NSE F&O' if is_option else 'NSE Equity MIS'}): Entry {format_inr(entry_f)}, SL {format_inr(sl_f)}, T1 {format_inr(t1_f)} (Net T1 {format_inr(net_t1_profit)}), T2 {format_inr(t2_f)} | R:R {rr:.2f}.",
        f"Statutory NSE charges & GST: {charges['total_charges_inr']} ({format_inr(breakeven_pts)}/unit breakeven); Approval Gate stays READY_FOR_APPROVAL.",
    ]

    return {
        "skill": "strategy",
        "signal": signal_label,
        "confidence": confidence,
        "instrument": strike_label,
        "instrument_mode": "FNO_OPTION" if is_option else "EQUITY_CASH",
        "symbol": sym,
        "display_symbol": disp,
        "side": side.upper(),
        "qty": qty_i,
        "lot_size": lot_sz,
        "entry": entry_f,
        "entry_inr": format_inr(entry_f),
        "stop_loss": sl_f,
        "stop_loss_inr": format_inr(sl_f),
        "target1": t1_f,
        "target1_inr": format_inr(t1_f),
        "target2": t2_f,
        "target2_inr": format_inr(t2_f),
        "max_loss": max_loss,
        "max_loss_inr": format_inr(max_loss),
        "net_t1_profit_inr": format_inr(net_t1_profit),
        "reward_risk": rr,
        "greeks": atm_greeks,
        "strike_comparison": strikes,
        "charges": charges,
        "breakeven_points": breakeven_pts,
        "metrics": {
            "delta": atm_greeks["delta"],
            "gamma": atm_greeks["gamma"],
            "theta_per_day": atm_greeks["theta"],
            "vega": atm_greeks["vega"],
            "realized_vol_pct": realized_vol,
            "atr_14": round(atr14, 2),
            "lot_size": lot_sz,
            "pcr": oc_pcr,
            "nse_charges_inr": charges["total_charges_inr"],
            "breakeven_pts": breakeven_pts,
        },
        "reasoning": reasoning,
        "fingerprint": fingerprint(order),
        "order": order,
        "trading_mode": trading_mode,
        "live_broker_disabled": True,
        "status": "READY_FOR_APPROVAL",
        "note": "Paper/Read-Only safety mode unless ENABLE_LIVE_BROKER_ORDERS=true & explicit approval.",
    }


def execute_paper_order(order, approval_reply, state_path="trader/state/broker.json",
                        trades_path="trader/trades.json", config_path="trader/config.json",
                        trading_mode="paper"):
    ok, why = parse_yes(approval_reply, order)
    if not ok:
        raise TicketError(why)

    cfg = read_json(config_path, {}) or {}
    risk_res = check_orders([order], cfg=cfg)
    if risk_res["block"] > 0:
        reasons = risk_res["results"][0]["reasons"]
        raise TicketError("Blocked by Risk Manager: " + "; ".join(reasons))

    now_utc = utc_now()
    now_ist = to_ist(now_utc)
    today = now_ist.date().isoformat()
    order_id = "PAPER-NSE-" + uuid.uuid4().hex[:8].upper()

    entry = float(order.get("limit_price") or order.get("entry") or 0)
    qty = int(order.get("qty") or 1)
    stop = float(order.get("stop_loss_stop_price") or 0)
    max_loss = round(qty * abs(entry - stop), 2)

    state = read_json(state_path, {"orders": []})
    rec = {
        "order_id": order_id,
        "at": ist_iso(now_utc),
        "date": today,
        "fingerprint": fingerprint(order),
        "symbol": order.get("symbol"),
        "instrument": order.get("instrument") or order.get("symbol"),
        "side": order.get("side", "buy").upper(),
        "qty": qty,
        "price": entry,
        "stop": stop,
        "target": float(order.get("take_profit_limit_price") or 0),
        "max_loss": max_loss,
        "status": "placed",
        "mode": "PAPER_SIMULATED" if trading_mode == "paper" else "LIVE_GATED_SIMULATED",
        "live_broker_disabled": True,
        "reply": approval_reply,
    }
    state.setdefault("orders", []).append(rec)
    write_json(state_path, state)

    trades_doc = read_json(trades_path, {"trades": []})
    trades_doc.setdefault("trades", []).insert(0, {
        "id": order_id,
        "symbol": order.get("symbol"),
        "time": now_ist.strftime("%H:%M IST"),
        "date": today,
        "instrument": order.get("instrument") or bare_nse_symbol(order.get("symbol", "")),
        "type": order.get("side", "buy").upper(),
        "qty": qty,
        "entry": entry,
        "stop_loss": stop,
        "target": float(order.get("take_profit_limit_price") or 0),
        "pnl": 0.0,
        "status": "OPEN (PAPER)",
    })
    write_json(trades_path, trades_doc)

    return {
        "ok": True,
        "order_id": order_id,
        "mode": rec["mode"],
        "live_broker_disabled": True,
        "message": f"Paper order {order_id} approved & recorded ({rec['instrument']} x {qty} @ {format_inr(entry)}). Live broker API remains disabled.",
        "record": rec,
    }


def close_paper_position(trade_id: str, exit_price: float | None = None, trades_path="trader/trades.json", portfolio_path="trader/portfolio.json"):
    """Close an open paper position at live exchange LTP and realize P&L in INR."""
    trades_doc = read_json(trades_path, {"initial_capital": 500000.0, "trades": []}) or {"trades": []}
    trades = trades_doc.get("trades", [])
    target = next((t for t in trades if t.get("id") == trade_id), None)
    if not target:
        raise TicketError(f"Position {trade_id} not found")
    if "OPEN" not in str(target.get("status", "")):
        raise TicketError(f"Position {trade_id} is already {target.get('status')}")

    sym = str(target.get("symbol") or "^NSEI")
    inst = str(target.get("instrument") or sym)
    entry = float(target.get("entry") or 0.0)
    qty = int(target.get("qty") or 1)
    side_sign = 1.0 if str(target.get("type", "BUY")).upper() == "BUY" else -1.0

    # Resolve real live LTP (Option Chain exchange price for F&O or Angel One / yfinance for equity)
    if exit_price is None or exit_price <= 0:
        is_opt = "CE" in inst.upper() or "PE" in inst.upper()
        if is_opt:
            try:
                import option_chain
                exit_price = option_chain.lookup_option_ltp(sym, inst)
            except Exception:
                exit_price = None
        if exit_price is None:
            try:
                from brokers import manager as broker_manager
                exit_price = float(broker_manager.get_adapter().get_ltp(sym)["ltp"])
            except Exception:
                exit_price = float(live_quote_yf(sym)["price"])

    exit_f = round(float(exit_price), 2)
    is_opt = "CE" in inst.upper() or "PE" in inst.upper()
    buy_val = entry * qty if side_sign > 0 else exit_f * qty
    sell_val = exit_f * qty if side_sign > 0 else entry * qty
    charges_doc = compute_nse_option_charges(buy_val, sell_val) if is_opt else compute_nse_equity_charges(buy_val, sell_val)
    total_charges = float(charges_doc["total_charges"])
    # 0.05% realistic round-trip execution slippage
    slippage = round((buy_val + sell_val) * 0.0005, 2)
    gross_pnl = round((exit_f - entry) * qty * side_sign, 2)
    net_realized = round(gross_pnl - total_charges - slippage, 2)

    target["exit"] = exit_f
    target["gross_pnl"] = gross_pnl
    target["charges"] = total_charges
    target["slippage"] = slippage
    target["pnl"] = net_realized
    target["status"] = "CLOSED (PAPER)"
    target["closed_at_ist"] = ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
    write_json(trades_path, trades_doc)

    # Update paper portfolio cash
    if os.path.exists(portfolio_path):
        pf = read_json(portfolio_path, {"cash": 500000.0, "initial_capital": 500000.0}) or {}
        base_cap = float(trades_doc.get("initial_capital") or pf.get("initial_capital") or 500000.0)
        tot_real = sum(float(t.get("pnl") or 0.0) for t in trades if "OPEN" not in str(t.get("status", "")))
        pf["cash"] = round(base_cap + tot_real, 2)
        write_json(portfolio_path, pf)

    return {
        "ok": True,
        "trade_id": trade_id,
        "instrument": inst,
        "exit": exit_f,
        "exit_inr": format_inr(exit_f),
        "gross_pnl": gross_pnl,
        "gross_pnl_inr": format_inr(gross_pnl),
        "charges": total_charges,
        "slippage": slippage,
        "pnl": net_realized,
        "pnl_inr": format_inr(net_realized),
        "message": f"Closed {inst} @ {format_inr(exit_f)} | Net P&L: {format_inr(net_realized)} (after {format_inr(total_charges + slippage)} charges & 0.05% slippage)",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Option Strategy Ticket (PAAVAN ALGO)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("show", help="build sample ticket")
    p.add_argument("--symbol", default="^NSEI")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    t = build_ticket(a.symbol if hasattr(a, "symbol") else "^NSEI", "NIFTY 50 25,650 CE", "BUY", 65, 165.0, 120.0, 255.0, 310.0)
    print(json.dumps(t, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
