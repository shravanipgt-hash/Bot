#!/usr/bin/env python3
"""Position Sizing & Kelly/ATR/Option-Chain Budget Manager for PAAVAN ALGO (NSE India, INR, IST).

Computes Half-Kelly Criterion fraction, ATR(14) & realized-volatility risk scaling,
Option Chain IV/PCR adjustment, 2026 NSE F&O lot sizing (65/30/60/120), live broker
margin reconciliation, and Delta-adjusted notional exposure in INR. Never places orders.
"""

import argparse
import json
import math
import os
import sys

from skills.india_market import (
    bare_nse_symbol,
    fetch_intraday_bars,
    format_inr,
    lot_size_for,
    normalize_nse_symbol,
)

DEFAULTS = {
    "budget": 500000,
    "currency": "INR",
    "cash_buffer_pct": 10,
    "max_position_pct": 50,
    "max_order_inr": 250000,
    "min_order_inr": 500,
    "max_loss_per_trade_inr": 5000,
    "max_daily_loss_inr": 15000,
    "max_trades_per_day": 5,
    "max_orders_per_day": 15,
    "min_reward_risk": 1.2,
    "require_stop": True,
    "no_entries_before": "09:30",
    "no_entries_after": "15:00",
    "flat_by": "15:20",
    "paper": True,
    "blocked": [],
}


class SizeError(Exception):
    pass


def shares_for(inr, per_unit):
    u, p = int(round(float(inr) * 100)), int(round(float(per_unit) * 100))
    if p <= 0 or u <= 0:
        return 0
    return u // p


def _realized_vol_pct(bars_list) -> float:
    closes = [float(b.get("c") or b.get("close") or 0) for b in (bars_list or []) if (b.get("c") or b.get("close"))]
    if len(closes) < 12:
        return 15.5
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(rets) < 8:
        return 15.5
    mean_r = sum(rets) / len(rets)
    var_r = sum((r - mean_r) ** 2 for r in rets) / max(len(rets) - 1, 1)
    # 5m bars: ~75 bars per NSE session x 252 sessions
    return round(min(65.0, max(6.0, math.sqrt(var_r * 75.0 * 252.0) * 100.0)), 2)


def _live_broker_margin(fallback_budget: float) -> tuple[float, str]:
    try:
        from brokers import manager as broker_manager
        st = broker_manager.get_broker_status()
        avail = float((st.get("margin") or {}).get("available_margin") or 0.0)
        if st.get("connected") and avail > 0:
            return avail, st.get("display_name") or st.get("active_broker") or "broker"
    except Exception:
        pass
    return fallback_budget, "Guardrail Budget"


def size_trade(
    plan,
    cfg=None,
    budget=None,
    option_premium=None,
    option_sl=None,
    win_prob=0.56,
    reward_risk=1.8,
    atr_value=None,
    spot_price=None,
    option_delta=0.52,
    instrument_mode="auto",
):
    c = dict(DEFAULTS)
    if cfg:
        c.update(cfg)
    sym = normalize_nse_symbol(plan.get("symbol") or "^NSEI")
    display = bare_nse_symbol(sym)
    cfg_budget = float(budget if budget is not None else (c.get("budget") or 500000))
    live_margin, margin_source = _live_broker_margin(cfg_budget)
    budget_val = min(cfg_budget, live_margin) if (live_margin > 0 and cfg_budget > 0) else max(cfg_budget, live_margin)
    if budget_val <= 0:
        budget_val = cfg_budget

    buf_pct = float(c.get("cash_buffer_pct") or 10)
    cap_pct = float(c.get("max_position_pct") or 50)
    max_order = float(c.get("max_order_inr") or 250000)
    max_loss = float(c.get("max_loss_per_trade_inr") or 5000)
    min_order = float(c.get("min_order_inr") or 500)

    # Fetch live intraday bars for true ATR(14) & realized volatility
    bars_payload = {}
    try:
        bars_payload = fetch_intraday_bars(sym, rng="5d", interval="5m")
        spot_price = spot_price or float(bars_payload["spot"])
        atr_value = atr_value or float(bars_payload.get("atr14") or (spot_price * 0.0025))
    except Exception:
        spot_price = spot_price or float(plan.get("entry") or 25000.0)
        atr_value = atr_value or round(spot_price * 0.0025, 2)

    realized_vol = _realized_vol_pct(bars_payload.get("bars"))

    # Pull Option Chain for live 2026 lot size, IV & PCR
    lot = lot_size_for(sym)
    oc_pcr = 1.0
    atm_iv = realized_vol
    try:
        import option_chain
        oc = option_chain.get_option_chain_full(sym)
        if instrument_mode != "equity":
            lot = int(oc.get("lot_size") or lot)
        oc_pcr = float(oc.get("pcr") or 1.0)
        atm_row = next((r for r in oc.get("rows", []) if r.get("is_atm")), None)
        if atm_row:
            atm_iv = round((float(atm_row.get("ce_iv") or realized_vol) + float(atm_row.get("pe_iv") or realized_vol)) / 2.0, 2)
    except Exception:
        pass

    is_fno = (lot > 1) and (instrument_mode != "equity")
    eff_lot = lot if is_fno else 1

    if option_premium is not None and option_premium > 0 and is_fno:
        unit_price = float(option_premium)
        sl_price = float(option_sl) if option_sl else round(unit_price * 0.72, 2)
        risk_per_unit = max(unit_price - sl_price, 1.0)
        eff_delta = abs(float(option_delta or 0.52))
    else:
        unit_price = float(plan.get("entry") or spot_price)
        sl_price = float(plan.get("stop") or (unit_price * 0.992))
        risk_per_unit = max(abs(unit_price - sl_price), unit_price * 0.003)
        eff_delta = 1.0

    # 1. Half-Kelly Criterion fraction (adjusted for IV/realized-vol dispersion)
    p = max(0.35, min(0.85, float(win_prob or 0.56)))
    rr = max(0.8, float(reward_risk or plan.get("reward_risk") or 1.8))
    raw_kelly = ((p * rr) - (1.0 - p)) / rr
    iv_rv_ratio = atm_iv / max(realized_vol, 6.0)
    kelly_mult = 0.45 if iv_rv_ratio > 1.3 else 0.50
    half_kelly = max(0.02, min(0.25, raw_kelly * kelly_mult))
    kelly_capital = round(budget_val * half_kelly, 2)

    # 2. Strict 1% Max Risk-Per-Trade + ATR & Realized-Volatility Risk Scaling
    one_pct_cap = round(budget_val * 0.01, 2)
    base_risk_cap = min(max_loss, one_pct_cap)
    atr_pct = (atr_value / spot_price) if spot_price else 0.0025
    vol_regime_mult = 0.72 if (atr_pct > 0.004 or realized_vol > 24.0) else (1.0 if realized_vol < 12.0 else 0.9)
    effective_max_loss = round(base_risk_cap * vol_regime_mult, 2)

    cash_buffer = round(budget_val * buf_pct / 100.0, 2)
    available = max(round(budget_val - cash_buffer, 2), 0.0)
    cap_inr = round(budget_val * cap_pct / 100.0, 2)

    limits = [
        {"name": "max loss (ATR/Vol)", "inr": effective_max_loss, "shares": shares_for(effective_max_loss, risk_per_unit),
         "how": "%s risk cap / %s risk" % (format_inr(effective_max_loss), format_inr(risk_per_unit))},
        {"name": "half-kelly", "inr": kelly_capital, "shares": shares_for(kelly_capital, unit_price),
         "how": "%.1f%% Half-Kelly of %s" % (half_kelly * 100, format_inr(budget_val))},
        {"name": "position cap", "inr": cap_inr, "shares": shares_for(cap_inr, unit_price),
         "how": "%s%% of %s" % (int(cap_pct), format_inr(budget_val))},
        {"name": "max order", "inr": max_order, "shares": shares_for(max_order, unit_price),
         "how": "%s cap / %s" % (format_inr(max_order), format_inr(unit_price))},
        {"name": "cash/margin", "inr": available, "shares": shares_for(available, unit_price),
         "how": "%s available (%s) / %s" % (format_inr(available), margin_source, format_inr(unit_price))},
    ]

    raw_qty = max(0, min(l["shares"] for l in limits))
    if is_fno:
        lots = max(1, raw_qty // eff_lot) if available >= eff_lot * unit_price else 0
        while lots > 1 and (lots * eff_lot * risk_per_unit) > effective_max_loss * 1.4:
            lots -= 1
        qty = lots * eff_lot
    else:
        qty = max(1, raw_qty) if available >= unit_price else 0
        lots = qty

    bound = min(limits, key=lambda l: l["shares"])["name"]
    for l in limits:
        l["binds"] = l["name"] == bound

    cost = round(qty * unit_price, 2)
    est_max_loss = round(qty * risk_per_unit, 2)
    risk_pct_of_cap = round((est_max_loss / budget_val) * 100.0, 2) if budget_val > 0 else 0.0
    notional_exposure = round(qty * spot_price * eff_delta, 2)
    capital_util_pct = round((cost / available) * 100.0, 2) if available > 0 else 0.0
    budget_ok = (qty > 0) and (cost >= min_order) and (cost <= available) and (est_max_loss <= one_pct_cap * 1.15)
    budget_verdict = "PASS" if budget_ok else "BLOCK"

    reasoning = [
        f"1% Risk-Per-Trade Guardrail ({margin_source}): usable capital {format_inr(available)}, max risk/trade capped at {format_inr(one_pct_cap)} (1.0% of {format_inr(budget_val)}).",
        f"5m ATR(14)={format_inr(atr_value)} ({atr_pct*100:.2f}%), Realized Vol={realized_vol:.1f}%, Option Chain ATM IV={atm_iv:.1f}% (PCR {oc_pcr}) -> Vol multiplier {vol_regime_mult:.2f}x.",
        f"Half-Kelly fraction: {half_kelly*100:.1f}% ({format_inr(kelly_capital)}) at p_win={p*100:.1f}% & R:R={rr:.2f}.",
        f"Allocated {qty} qty ({lots} {'lot x ' + str(eff_lot) if is_fno else 'equity shares'}), bound by '{bound}'; deployed {format_inr(cost)} ({capital_util_pct:.1f}%), Stop Risk {format_inr(est_max_loss)} ({risk_pct_of_cap:.2f}%) -> Budget {budget_verdict}.",
    ]
    confidence = int(min(94, max(40, round(69 + (half_kelly * 75) - (0 if budget_ok else 25)))))

    return {
        "skill": "budget",
        "verdict": budget_verdict,
        "symbol": sym,
        "display_symbol": display,
        "currency": "INR",
        "timezone": "IST",
        "lot_size": eff_lot,
        "lots": lots,
        "qty": qty,
        "instrument_mode": "FNO_OPTION" if is_fno else "EQUITY_CASH",
        "unit_price": round(unit_price, 2),
        "unit_price_inr": format_inr(unit_price),
        "risk_per_unit": round(risk_per_unit, 2),
        "cost": cost,
        "cost_inr": format_inr(cost),
        "max_loss": est_max_loss,
        "max_loss_inr": format_inr(est_max_loss),
        "risk_per_trade_pct": risk_pct_of_cap,
        "budget": budget_val,
        "budget_inr": format_inr(budget_val),
        "broker_margin": round(live_margin, 2),
        "broker_margin_inr": format_inr(live_margin),
        "margin_source": margin_source,
        "cash_available": available,
        "cash_available_inr": format_inr(available),
        "cash_buffer": cash_buffer,
        "bound_by": bound,
        "limits": limits,
        "metrics": {
            "half_kelly_pct": round(half_kelly * 100, 2),
            "kelly_capital_inr": format_inr(kelly_capital),
            "atr_14": round(atr_value, 2),
            "realized_vol_pct": realized_vol,
            "atm_iv_pct": atm_iv,
            "pcr": oc_pcr,
            "lot_size": eff_lot,
            "risk_per_trade_pct": risk_pct_of_cap,
            "one_pct_cap_inr": format_inr(one_pct_cap),
            "vol_regime_mult": vol_regime_mult,
            "broker_margin_inr": format_inr(live_margin),
            "delta_exposure_inr": format_inr(notional_exposure),
            "capital_utilization_pct": capital_util_pct,
        },
        "confidence": confidence,
        "reasoning": reasoning,
        "refusal": None if (qty > 0 and cost >= min_order) else "Order below min lot/capital",
        "paper": bool(c.get("paper", True)),
        "flat_by": c.get("flat_by", "15:20"),
    }


def run_budget_api(
    plan,
    cfg=None,
    option_premium=None,
    option_sl=None,
    win_prob=0.56,
    reward_risk=1.8,
    atr_value=None,
    spot_price=None,
    option_delta=0.52,
    instrument_mode="auto",
):
    return size_trade(
        plan,
        cfg=cfg,
        option_premium=option_premium,
        option_sl=option_sl,
        win_prob=win_prob,
        reward_risk=reward_risk,
        atr_value=atr_value,
        spot_price=spot_price,
        option_delta=option_delta,
        instrument_mode=instrument_mode,
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE Kelly/ATR Position Sizing (PAAVAN ALGO)")
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--config", default="trader/config.json")
    ap.add_argument("--budget", type=float)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    plan = {"symbol": "^NSEI", "entry": 25000.0, "stop": 24850.0, "target": 25300.0}
    if os.path.exists(a.plan):
        with open(a.plan, encoding="utf-8") as fh:
            plan = json.load(fh)
    cfg = {}
    if os.path.exists(a.config):
        with open(a.config, encoding="utf-8") as fh:
            cfg = json.load(fh)
    res = size_trade(plan, cfg=cfg, budget=a.budget)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print("%s Sizing: %d qty (%d lots) | Capital %s | Max Risk %s | Half-Kelly %.1f%% | RV %.1f%%" % (
            res["display_symbol"], res["qty"], res["lots"], res["cost_inr"], res["max_loss_inr"],
            res["metrics"]["half_kelly_pct"], res["metrics"]["realized_vol_pct"]
        ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
