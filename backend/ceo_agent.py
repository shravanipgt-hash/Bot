"""Master CEO Orchestrator Agent (24x7 Autonomous Multi-Stock Rotation Loop).

Modes:
- Live Market Mode (09:15-15:30 IST, Mon-Fri): scans 200+ NSE F&O + NIFTY 500 liquid
  equities, rotates through top momentum candidates, convenes all 11 agents, and
  auto-executes safe Paper Trades when CEO Conviction >= 68% and Risk == PASS.
- Overnight & Weekend Research/Training Mode: ingests Moneycontrol RSS news, runs full
  NSE universe scan, rotates candidates, runs TimeMachine backtests, calibrates SQLite
  agent weights, and publishes ALL generated multi-stock signals into Trade Queue & Feed.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import os
import time
import uuid
from typing import Any, Dict, List, Optional

import option_chain
import orchestrator
import trainer
from brokers import manager as broker_manager
from skills import check, scan, ticket
from skills.india_market import (
    NSE_CLOSE,
    NSE_OPEN,
    bare_nse_symbol,
    format_inr,
    ist_now,
    normalize_nse_symbol,
    trading_day_nse,
)

CONVICTION_GATE = 68.0
INDICES_ROTATION = ["^NSEI", "^NSEBANK", "NIFTY_FIN_SERVICE.NS"]


def detect_ceo_schedule(now: Optional[_dt.datetime] = None) -> tuple[str, bool, str, bool]:
    """Institutional IST Session Rules:
    - 09:15-09:30 IST: Opening Range Observation only (no entries)
    - 09:30-14:45 IST: Autonomous scan & execution Window
    - 14:45-15:15 IST: Position Management Only (no fresh entries)
    - 15:15-15:25 IST: Auto Square-Off Open Intraday Paper Positions
    - 15:30-09:15 IST & Weekends/Holidays: 24x7 Overnight Research & Calibration
    """
    cur = now or ist_now()
    is_td, _ = trading_day_nse(cur.date())
    t = cur.time()
    if is_td:
        if _dt.time(9, 15) <= t < _dt.time(9, 30):
            return "24x7 ACTIVE — 09:15–09:30 IST ORB Observation (No Entries)", True, "ORB_OBSERVATION", False
        if _dt.time(9, 30) <= t < _dt.time(14, 45):
            return "24x7 ACTIVE — 09:30–14:45 IST Live Execution Window", True, "LIVE_EXECUTION", True
        if _dt.time(14, 45) <= t < _dt.time(15, 15):
            return "24x7 ACTIVE — 14:45–15:15 IST Position Management Only", True, "MANAGEMENT_ONLY", False
        if _dt.time(15, 15) <= t < _dt.time(15, 25):
            return "24x7 ACTIVE — 15:15–15:25 IST Intraday Auto Square-Off", True, "AUTO_SQUAREOFF", False
        if _dt.time(15, 25) <= t < _dt.time(15, 30):
            return "24x7 ACTIVE — 15:25–15:30 IST Pre-Close Settlement", True, "PRE_CLOSE", False

    label = "Weekend Research & Training" if cur.weekday() >= 5 else ("Holiday Research & Training" if not is_td else "Overnight Research & Calibration")
    return f"24x7 ACTIVE — {label}", False, "OVERNIGHT_RESEARCH", False


def detect_ceo_mode() -> tuple[str, bool]:
    lbl, live_mkt, _, _ = detect_ceo_schedule()
    return lbl, live_mkt


def _derive_agent_vote(agent: Dict[str, Any], spot: float, max_pain: int) -> str:
    key = agent["key"]
    data = agent.get("data") or {}
    if key == "risk":
        results = data.get("results") or [{}]
        return "PASS" if results[0].get("verdict") == "PASS" else "BLOCK"
    if key == "budget":
        return str(data.get("verdict") or "PASS")
    if key in ("alert", "exit"):
        return "PASS"
    if key == "scanner":
        return str(data.get("vote") or "BULLISH")
    if key == "news":
        return str(data.get("vote") or data.get("sentiment") or "NEUTRAL")
    if key == "entry":
        return str(data.get("vote") or ("BULLISH" if (data.get("metrics") or {}).get("ema_trend") == "BULLISH" else "BEARISH"))
    if key == "timemachine":
        p_green = (data.get("mc") or {}).get("p_green", 0.5)
        return "BULLISH" if p_green >= 0.52 else "BEARISH"
    if key == "analyst":
        g = data.get("revenue_growth_yoy")
        return "BULLISH" if (g is None or g >= 0) else "BEARISH"
    if key == "insiders":
        b = str(data.get("institutional_bias") or "")
        return "BULLISH" if "BUY" in b or "ACCUM" in b else ("BEARISH" if "SELL" in b or "DIST" in b else "NEUTRAL")
    if key == "strategy":
        return "BULLISH" if data.get("side", "BUY") == "BUY" else "BEARISH"
    return "BULLISH" if spot >= max_pain else "NEUTRAL"


def _build_scanner_queue_item(row: Dict[str, Any]) -> Dict[str, Any]:
    """Convert any NSE Full-Universe Scanner setup into a complete, tradeable Signal Feed item."""
    direction = str(row.get("direction") or "BULLISH").upper()
    is_bull = direction == "BULLISH"
    score = float(row.get("score") or row.get("conviction") or 64.0)
    action_badge = ("ACTIONABLE BUY" if is_bull else "ACTIONABLE SELL") if score >= 68.0 else "WATCHLIST"
    signal_title = (
        ("STRONG BUY SIGNAL" if score >= 76 else "BUY SIGNAL")
        if is_bull
        else ("STRONG SELL SIGNAL" if score >= 76 else "SELL SIGNAL")
    )
    qty = max(1, min(100, int(25000.0 / max(float(row.get("entry") or 100.0), 1.0))))
    inst = f"{row['display_symbol']} NSE EQ"
    cap = round(qty * float(row["entry"]), 2)
    order = {
        "symbol": row["symbol"],
        "display_symbol": row["display_symbol"],
        "instrument": inst,
        "side": "buy" if is_bull else "sell",
        "qty": qty,
        "type": "limit",
        "limit_price": row["entry"],
        "stop_loss_stop_price": row["stop_loss"],
        "take_profit_limit_price": row["target1"],
        "target2": row["target2"],
        "time_in_force": "day",
        "order_class": "bracket",
        "exchange": "NSE",
        "currency": "INR",
    }
    sig_card = {
        "signal": signal_title,
        "confidence": int(round(score)),
        "symbol": row["symbol"],
        "display_symbol": row["display_symbol"],
        "instrument": inst,
        "instrument_mode": "Equity Cash",
        "option_type": "EQ",
        "strike": 0,
        "spot": row["price"],
        "spot_inr": row["price_inr"],
        "entry": row["entry"],
        "entry_inr": row["entry_inr"],
        "stop_loss": row["stop_loss"],
        "stop_loss_inr": row["stop_loss_inr"],
        "target1": row["target1"],
        "target1_inr": row["target1_inr"],
        "target2": row["target2"],
        "target2_inr": row["target2_inr"],
        "qty": qty,
        "lots": qty,
        "lot_size": 1,
        "capital_required": cap,
        "capital_required_inr": format_inr(cap),
        "reward_risk": row["reward_risk"],
        "expiry": "CASH",
        "pcr": 1.0,
        "risk_verdict": "PASS",
        "order": order,
        "rationale": f"NSE Scanner Rank #{row.get('rank', '-')} ({row['setup_pattern']}): RSI {row['rsi']}, RelVol {row['rel_vol']}x, {row['change_pct']:+.2f}% change.",
    }
    return {
        "id": "SCN-" + uuid.uuid4().hex[:8].upper(),
        "timestamp_ist": ist_now().strftime("%H:%M:%S IST"),
        "symbol": row["symbol"],
        "display_symbol": row["display_symbol"],
        "instrument": inst,
        "instrument_mode": "Equity Cash",
        "direction": direction,
        "conviction": round(score, 1),
        "risk_verdict": "PASS",
        "entry_inr": row["entry_inr"],
        "stop_loss_inr": row["stop_loss_inr"],
        "target1_inr": row["target1_inr"],
        "qty": qty,
        "status": "ACTIONABLE" if score >= 68.0 else "WATCHLIST",
        "action_badge": action_badge,
        "setup_pattern": row.get("setup_pattern", ""),
        "order_id": None,
        "signal": sig_card,
    }


class MasterCEOAgent:
    _instance: Optional["MasterCEOAgent"] = None

    def __init__(self) -> None:
        self.running: bool = False
        self.mode_label: str = "24x7 ACTIVE — Overnight Research & Calibration"
        self.schedule_window: str = "OVERNIGHT_RESEARCH"
        self.can_auto_execute: bool = False
        self.kill_switch_active: bool = False
        self.consecutive_losses_today: int = 0
        self.is_live_market: bool = False
        self.current_symbol: str = "RELIANCE.NS"
        self.current_display: str = "RELIANCE"
        self.ceo_conviction: float = 0.0
        self.trade_approved: bool = False
        self.executive_thesis: str = "Initializing 24x7 Multi-Stock Master CEO Orchestrator..."
        self.conflict_resolution: str = "Awaiting first Bull vs Bear council debate..."
        self.pre_market_watchlist: List[Dict[str, Any]] = []
        self.trade_queue: List[Dict[str, Any]] = []
        self.signal_feed: List[Dict[str, Any]] = []
        self.moneycontrol_headlines: List[Dict[str, Any]] = []
        self.last_cycle_ist: Optional[str] = None
        self.cycle_count: int = 0
        self.latest_pipeline: Optional[Dict[str, Any]] = None
        self.cycle_logs: List[Dict[str, Any]] = []
        self._recent_symbols: List[str] = []
        self._last_executed_ts: Dict[str, float] = {}
        self._task: Optional[asyncio.Task] = None

    @classmethod
    def instance(cls) -> "MasterCEOAgent":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _log(self, msg: str, status: str = "Completed", latency: str = "-") -> None:
        entry = {
            "timestamp_ist": ist_now().strftime("%H:%M:%S IST"),
            "agent": "CEO Orchestrator",
            "status": status,
            "latency": latency,
            "confidence": int(round(self.ceo_conviction or 85)),
            "message": msg,
        }
        self.cycle_logs.append(entry)
        if len(self.cycle_logs) > 80:
            self.cycle_logs = self.cycle_logs[-80:]
        orchestrator.AutoPilotManager.instance().push_log(entry)

    def _evaluate_candidate(
        self,
        market_svc: Any,
        eval_sym: str,
        prompt: str,
        weights: Dict[str, Any],
        live_mkt: bool,
        can_auto_execute: bool = False,
        window_code: str = "OVERNIGHT_RESEARCH",
    ) -> Dict[str, Any]:
        pipeline = orchestrator.run_sequential_pipeline(
            prompt=prompt,
            symbol=eval_sym,
            trading_mode="paper",
            market_svc=market_svc,
        )
        oc = option_chain.get_option_chain_full(pipeline["symbol"])
        sig = pipeline["signal"]
        agents = pipeline["agents"]

        scan_data = next((a["data"] for a in agents if a["key"] == "scanner"), {})
        if scan_data.get("top_best_trades"):
            self.pre_market_watchlist = scan_data["top_best_trades"]

        news_data = next((a["data"] for a in agents if a["key"] == "news"), {})
        if news_data.get("items"):
            self.moneycontrol_headlines = news_data["items"][:12]

        bull_weight = 0.0
        bear_weight = 0.0
        total_wt = 0.0
        votes_payload = []

        for ag in agents:
            w_meta = weights.get(ag["key"], {"accuracy_pct": 75.0, "weight": 1.0, "skill_level": "Pro"})
            vote = _derive_agent_vote(ag, oc["spot"], oc["max_pain"])
            ag["vote"] = vote
            ag["accuracy_pct"] = w_meta["accuracy_pct"]
            ag["weight"] = w_meta["weight"]
            ag["skill_level"] = w_meta["skill_level"]

            conf = float(ag.get("confidence") or 70.0)
            wt = float(w_meta["weight"])
            if vote in ("BULLISH", "PASS"):
                bull_weight += conf * wt
            elif vote in ("BEARISH", "BLOCK"):
                bear_weight += conf * wt
            total_wt += 100.0 * wt
            votes_payload.append({"key": ag["key"], "vote": vote, "confidence": conf, "weight": wt})

        dominant_side = "BULLISH" if bull_weight >= bear_weight else "BEARISH"
        raw_conv = (max(bull_weight, bear_weight) / max(total_wt * 0.85, 1.0)) * 100.0
        if oc["pcr"] >= 1.0 and dominant_side == "BULLISH":
            raw_conv += 5.5
        elif oc["pcr"] < 0.85 and dominant_side == "BEARISH":
            raw_conv += 5.5
        ceo_conv = round(min(96.0, max(54.0, raw_conv)), 1)

        entry_v = next((a["vote"] for a in agents if a["key"] == "entry"), "NEUTRAL")
        news_v = next((a["vote"] for a in agents if a["key"] == "news"), "NEUTRAL")
        ptr_v = next((a["vote"] for a in agents if a["key"] == "insiders"), "NEUTRAL")
        risk_v = next((a["vote"] for a in agents if a["key"] == "risk"), "PASS")
        budget_v = next((a["vote"] for a in agents if a["key"] == "budget"), "PASS")
        size_m = next((a.get("metrics") or {} for a in agents if a["key"] == "budget"), {})
        feed_offline = sig.get("feed_status") == "FEED_OFFLINE" or sig.get("entry", 0) <= 0

        approved = (ceo_conv >= CONVICTION_GATE) and (risk_v == "PASS") and (budget_v == "PASS") and not feed_offline
        debate = (
            f"Council Debate -> Entry({entry_v}) vs News({news_v}) vs Insiders({ptr_v}) | "
            f"Budget({budget_v}, Half-Kelly={size_m.get('half_kelly_pct', 'N/A')}%, Risk={size_m.get('risk_per_trade_pct', '1.0')}%) | Risk={risk_v}. "
            f"Consensus: {dominant_side} ({ceo_conv}% conviction)."
        )

        gate_note = (
            "FEED_OFFLINE (Option execution blocked)"
            if feed_offline
            else (
                "APPROVED & EXECUTED (Triple Gate >=68% + Risk PASS + Budget PASS)"
                if (approved and can_auto_execute)
                else (
                    f"SIGNAL READY ({window_code} window — manual Paper Trade available)"
                    if approved
                    else "WATCHLIST (Requires Conviction >=68% + Risk PASS + Budget PASS)"
                )
            )
        )
        thesis = (
            f"CEO Thesis ({pipeline['display_symbol']} [{sig.get('instrument_mode', 'F&O')}] @ {format_inr(oc['spot'])}): "
            f"{dominant_side} bias with {ceo_conv}% weighted conviction. "
            f"Option Chain PCR {oc['pcr']}, Max Pain {oc['max_pain']:,}, Support {oc['support']:,}, Resistance {oc['resistance']:,}. "
            f"Setup: {sig['instrument']} at {sig['entry_inr']} (SL {sig['stop_loss_inr']}, T1 {sig['target1_inr']}, T2 {sig['target2_inr']}). "
            f"{gate_note}."
        )

        dec_id = "CEO-" + uuid.uuid4().hex[:8].upper()
        trainer.record_decision(
            decision_id=dec_id,
            symbol=pipeline["symbol"],
            instrument=sig["instrument"],
            direction=dominant_side,
            ceo_conviction=ceo_conv,
            approved=approved,
            thesis=thesis,
            votes=votes_payload,
        )

        if not live_mkt:
            tm_data = next((a["data"] for a in agents if a["key"] == "timemachine"), {})
            p_green = float((tm_data.get("mc") or {}).get("p_green", 0.56))
            calib_scores = {a["key"]: (p_green if a["vote"] == dominant_side or a["vote"] == "PASS" else 1.0 - p_green) for a in agents}
            new_weights = trainer.overnight_calibrate_from_backtest(calib_scores)
            for ag in agents:
                if ag["key"] in new_weights:
                    ag["accuracy_pct"] = new_weights[ag["key"]]["accuracy_pct"]
                    ag["skill_level"] = new_weights[ag["key"]]["skill_level"]

        # Safe Autonomous Execution strictly during 09:30-14:45 IST + Conviction >= 68% + Risk PASS + Budget PASS
        exec_status = "WATCHLIST"
        order_id = None
        if approved and can_auto_execute:
            last_t = self._last_executed_ts.get(pipeline["symbol"], 0.0)
            if (time.time() - last_t) >= 600.0:
                try:
                    res = broker_manager.route_order(sig["order"], approval_reply="yes", trading_mode="paper")
                    self._last_executed_ts[pipeline["symbol"]] = time.time()
                    exec_status = "EXECUTED_PAPER"
                    order_id = res.get("order_id")
                    self._log(
                        f"CEO Auto-Executed Safe Paper Trade [{order_id}]: {sig['instrument']} x {sig['qty']} @ {sig['entry_inr']} ({ceo_conv}%)",
                        status="Completed",
                    )
                except Exception as exc:
                    exec_status = "QUEUED_APPROVAL"
                    self._log(f"CEO Paper Execution Blocked ({pipeline['display_symbol']}): {exc}", status="Completed")
            else:
                exec_status = "ACTIVE_POSITION"
        elif approved:
            exec_status = "ACTIONABLE"

        action_badge = ("ACTIONABLE BUY" if dominant_side == "BULLISH" else "ACTIONABLE SELL") if approved else "WATCHLIST"
        queue_item = {
            "id": dec_id,
            "timestamp_ist": ist_now().strftime("%H:%M:%S IST"),
            "symbol": pipeline["symbol"],
            "display_symbol": pipeline["display_symbol"],
            "instrument": sig["instrument"],
            "instrument_mode": sig.get("instrument_mode", "F&O Option"),
            "direction": dominant_side,
            "conviction": ceo_conv,
            "risk_verdict": risk_v,
            "entry_inr": sig["entry_inr"],
            "stop_loss_inr": sig["stop_loss_inr"],
            "target1_inr": sig["target1_inr"],
            "qty": sig["qty"],
            "status": exec_status,
            "action_badge": action_badge,
            "setup_pattern": "11-Agent Council",
            "order_id": order_id,
            "signal": sig,
        }
        return {
            "pipeline": pipeline,
            "ceo_conv": ceo_conv,
            "approved": approved,
            "debate": debate,
            "thesis": thesis,
            "queue_item": queue_item,
        }

    def _auto_square_off_intraday(self, market_svc: Any) -> None:
        """Close all open intraday paper positions during 15:15-15:25 IST."""
        try:
            trades_path = os.path.join(market_svc.TRADER_DIR, "trades.json")
            portfolio_path = os.path.join(market_svc.TRADER_DIR, "portfolio.json")
            doc = ticket.read_json(trades_path, {"trades": []}) or {"trades": []}
            open_rows = [t for t in (doc.get("trades") or []) if "OPEN" in str(t.get("status", ""))]
            for row in open_rows:
                try:
                    res = ticket.close_paper_position(row["id"], trades_path=trades_path, portfolio_path=portfolio_path)
                    self._log(f"15:15–15:25 IST Auto Square-Off: {res['message']}", status="Completed")
                except Exception as exc:
                    self._log(f"Auto Square-Off failed ({row.get('id')}): {exc}", status="Failed")
        except Exception:
            pass

    def run_cycle_sync(self, market_svc: Any, prompt: Optional[str] = None, symbol: Optional[str] = None) -> Dict[str, Any]:
        mode_lbl, live_mkt, win_code, can_exec = detect_ceo_schedule()
        self.mode_label = mode_lbl
        self.is_live_market = live_mkt
        self.schedule_window = win_code
        self.consecutive_losses_today = check._consecutive_losses_today(ist_now().date().isoformat())
        self.kill_switch_active = self.consecutive_losses_today >= 3
        self.can_auto_execute = bool(can_exec and not self.kill_switch_active)

        if win_code == "AUTO_SQUAREOFF":
            self._auto_square_off_intraday(market_svc)

        trainer.init_db()
        weights = trainer.get_agent_weights()

        # 1. Scan full NSE universe (200+ NSE F&O + NIFTY 500 liquid equities)
        scan_full = scan.run_scan_api(limit=250)
        top_rows = scan_full.get("top_best_trades") or []
        top_stocks = [r["symbol"] for r in top_rows if r.get("symbol")]
        fallback_pool = ["RELIANCE.NS", "HDFCBANK.NS", "TCS.NS", "INFY.NS", "SBIN.NS", "ICICIBANK.NS"]
        idx_pick = INDICES_ROTATION[self.cycle_count % len(INDICES_ROTATION)]

        pool: List[str] = []
        if symbol:
            pool.append(normalize_nse_symbol(symbol))
        for s in [*top_stocks, idx_pick, *fallback_pool]:
            ns = normalize_nse_symbol(s)
            if ns not in pool:
                pool.append(ns)

        if symbol:
            eval_batch = [normalize_nse_symbol(symbol)] + [s for s in pool if s != normalize_nse_symbol(symbol)][:2]
        else:
            unseen = [s for s in pool if s not in self._recent_symbols[-4:]]
            lead = unseen[0] if unseen else pool[self.cycle_count % len(pool)]
            # Always evaluate 2 top diverse NSE equities + 1 F&O index in rotation
            eq_cands = [s for s in pool if not s.startswith("^") and "FIN" not in s and s != lead]
            eval_batch = [lead] + ([idx_pick] if idx_pick != lead else eq_cands[:1]) + eq_cands[1:2]

        self._recent_symbols.extend(eval_batch)
        if len(self._recent_symbols) > 15:
            self._recent_symbols = self._recent_symbols[-15:]

        self._log(
            f"{mode_lbl} | Full Universe ({scan_full['counts']['scanned']} stocks) -> Deep Council Batch: {', '.join(bare_nse_symbol(s) for s in eval_batch)}",
            status="Active",
        )

        # 2. Deep 11-agent evaluation on rotated batch
        best_eval: Optional[Dict[str, Any]] = None
        evaluated_syms = set()
        deep_items: List[Dict[str, Any]] = []
        for idx_i, cand_sym in enumerate(eval_batch):
            use_prompt = (prompt if (idx_i == 0 and prompt) else f"CEO 24x7 Multi-Stock Analysis for {bare_nse_symbol(cand_sym)}")
            res = self._evaluate_candidate(
                market_svc, cand_sym, use_prompt, weights, live_mkt,
                can_auto_execute=self.can_auto_execute, window_code=win_code,
            )
            deep_items.append(res["queue_item"])
            evaluated_syms.add(res["queue_item"]["symbol"])
            if best_eval is None or res["ceo_conv"] > best_eval["ceo_conv"]:
                best_eval = res

        # 3. Include ALL remaining scanned stocks into Signal Feed & Trade Queue (complete visibility!)
        extra_scanner_items = [_build_scanner_queue_item(r) for r in top_rows if r["symbol"] not in evaluated_syms][:10]
        combined_queue = deep_items + extra_scanner_items
        seen_q = set()
        merged_queue: List[Dict[str, Any]] = []
        for item in combined_queue + self.trade_queue:
            if item["symbol"] not in seen_q:
                seen_q.add(item["symbol"])
                merged_queue.append(item)
        self.trade_queue = merged_queue[:20]
        self.signal_feed = (deep_items + extra_scanner_items + self.signal_feed)[:25]

        assert best_eval is not None
        lead_pipeline = best_eval["pipeline"]
        self.current_symbol = lead_pipeline["symbol"]
        self.current_display = lead_pipeline["display_symbol"]
        self.ceo_conviction = best_eval["ceo_conv"]
        self.trade_approved = best_eval["approved"]
        self.conflict_resolution = best_eval["debate"]
        self.executive_thesis = best_eval["thesis"]
        self.last_cycle_ist = ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
        self.cycle_count += 1
        self.latest_pipeline = lead_pipeline
        if top_rows:
            self.pre_market_watchlist = top_rows

        self._log(
            f"Cycle #{self.cycle_count} finished | Top Pick: {self.current_display} ({self.ceo_conviction}%) | Feed Signals: {len(self.trade_queue)}",
            status="Completed",
        )
        return self.snapshot()

    async def start_background_loop(self, market_svc: Any) -> None:
        if self._task and not self._task.done():
            return
        self.running = True

        async def _worker() -> None:
            await asyncio.sleep(2.0)
            while self.running:
                try:
                    await asyncio.to_thread(self.run_cycle_sync, market_svc)
                except Exception as exc:
                    self._log(f"CEO background cycle error: {exc}", status="Failed")
                sleep_sec = 180 if self.is_live_market else 300
                await asyncio.sleep(sleep_sec)

        self._task = asyncio.create_task(_worker())

    def stop_background_loop(self) -> None:
        self.running = False
        if self._task and not self._task.done():
            self._task.cancel()

    def snapshot(self) -> Dict[str, Any]:
        mode_lbl, live_mkt, win_code, can_exec = detect_ceo_schedule()
        consec = check._consecutive_losses_today(ist_now().date().isoformat())
        ks_active = consec >= 3
        return {
            "running": self.running,
            "mode_label": mode_lbl,
            "is_live_market": live_mkt,
            "schedule_window": win_code,
            "can_auto_execute": bool(can_exec and not ks_active),
            "kill_switch_active": ks_active,
            "consecutive_losses_today": consec,
            "current_symbol": self.current_symbol,
            "current_display": self.current_display,
            "ceo_conviction": self.ceo_conviction,
            "conviction_threshold": CONVICTION_GATE,
            "trade_approved": self.trade_approved,
            "executive_thesis": self.executive_thesis,
            "conflict_resolution": self.conflict_resolution,
            "pre_market_watchlist": self.pre_market_watchlist[:15],
            "trade_queue": self.trade_queue[:20],
            "signal_feed": self.signal_feed[:25],
            "moneycontrol_headlines": self.moneycontrol_headlines[:10],
            "last_cycle_ist": self.last_cycle_ist,
            "cycle_count": self.cycle_count,
            "agent_weights": trainer.get_agent_weights(),
            "recent_decisions": trainer.recent_decisions(8),
            "cycle_logs": list(self.cycle_logs[-30:]),
            "latest_pipeline": self.latest_pipeline,
        }
