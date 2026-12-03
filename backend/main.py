"""FastAPI backend for PAAVAN ALGO — AI Trading Intelligence (NSE/BSE, INR, IST)."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import ceo_agent
import market_service
import option_chain
import orchestrator
import trainer
from brokers import manager as broker_manager
from skills import alerts, check, entry, exit as exit_skill, facts, news, ptr, scan, size, ticket, timemachine
from skills.india_market import format_inr, ist_now, live_quote_yf, normalize_nse_symbol


@asynccontextmanager
async def lifespan(app: FastAPI):
    trainer.init_db()
    ceo = ceo_agent.MasterCEOAgent.instance()
    await ceo.start_background_loop(market_service)
    yield
    ceo.stop_background_loop()


app = FastAPI(
    title="PAAVAN ALGO — AI Trading Intelligence API",
    version="3.0.0",
    description="24x7 Autonomous Indian NSE/BSE Equities & F&O Trading System with Master CEO Orchestrator & 11 Day Trader Skills",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalysisRequest(BaseModel):
    prompt: str = "Analyse NIFTY and find the best options trading opportunity."
    symbol: Optional[str] = None
    trading_mode: str = "paper"


class SkillRunRequest(BaseModel):
    symbol: str = "^NSEI"
    symbols: Optional[List[str]] = None
    entry: Optional[float] = None
    stop: Optional[float] = None
    target: Optional[float] = None
    mode: str = "daily"
    setup: str = "orb"
    interval: str = "5m"


class PlaceOrderRequest(BaseModel):
    order: Dict[str, Any]
    approval_reply: str = "yes"
    trading_mode: str = "paper"


class ChatRequest(BaseModel):
    message: str
    symbol: Optional[str] = None
    trading_mode: str = "paper"


class ConfigUpdateRequest(BaseModel):
    budget: Optional[float] = None
    max_loss_per_trade_inr: Optional[float] = None
    max_daily_loss_inr: Optional[float] = None
    max_trades_per_day: Optional[int] = None
    no_entries_before: Optional[str] = None
    no_entries_after: Optional[str] = None
    flat_by: Optional[str] = None


class AutoPilotStartRequest(BaseModel):
    interval_minutes: int = 5
    prompt: str = "Analyse NIFTY and find the best options trading opportunity."
    trading_mode: str = "paper"


class BrokerConfigRequest(BaseModel):
    broker: str = "paper"
    client_id: Optional[str] = None
    api_key: Optional[str] = None
    access_token: Optional[str] = None
    mpin: Optional[str] = None
    totp: Optional[str] = None
    auth_mode: Optional[str] = None
    set_active: bool = True


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": "PAAVAN ALGO",
        "market": "NSE/BSE",
        "currency": "INR",
        "timezone": "IST",
        "time_ist": ist_now().strftime("%Y-%m-%d %H:%M:%S IST"),
        "live_broker_disabled": True,
    }


@app.get("/api/market/indices")
def get_indices():
    return market_service.get_indices_snapshot()


@app.get("/api/market/candles")
def get_candles(symbol: str = Query("^NSEI"), interval: str = Query("5m")):
    try:
        return market_service.get_candles(symbol=symbol, interval=interval)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/market/option-chain")
@app.get("/api/option-chain")
def get_option_chain(symbol: str = Query("NIFTY"), expiry: Optional[str] = Query(None)):
    try:
        return option_chain.get_option_chain_full(symbol=symbol, expiry=expiry)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/ceo/status")
def get_ceo_status():
    return ceo_agent.MasterCEOAgent.instance().snapshot()


@app.post("/api/ceo/run-cycle")
@app.post("/api/ceo/cycle")
def run_ceo_cycle(req: Optional[AnalysisRequest] = None):
    r = req or AnalysisRequest()
    try:
        return ceo_agent.MasterCEOAgent.instance().run_cycle_sync(
            market_svc=market_service,
            prompt=r.prompt if req else None,
            symbol=r.symbol if req else None,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/scanner/top")
def get_scanner_top(limit: int = Query(140)):
    try:
        return scan.run_scan_api(limit=limit)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/trainer/weights")
def get_trainer_weights():
    return {
        "weights": trainer.get_agent_weights(),
        "recent_decisions": trainer.recent_decisions(12),
    }


@app.post("/api/trainer/outcome")
def record_trainer_outcome(decision_id: str, won: bool, pnl_inr: float = 0.0):
    return {"weights": trainer.calibrate_from_outcome(decision_id, won=won, pnl_inr=pnl_inr)}


@app.get("/api/market/heatmap")
def get_heatmap():
    try:
        return market_service.get_heatmap()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/analysis/run")
def run_analysis(req: AnalysisRequest):
    try:
        return market_service.run_full_analysis(
            prompt=req.prompt,
            symbol=req.symbol,
            trading_mode=req.trading_mode,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------- Individual 11 Skill Endpoints ----------------

@app.get("/api/skills/scan")
def skill_scan_get(symbol: Optional[str] = Query(None), limit: int = Query(250), mode: str = Query("daily")):
    syms = [symbol] if symbol else None
    return scan.run_scan_api(symbols=syms, mode=mode, limit=limit)


@app.post("/api/skills/scan")
def skill_scan(req: SkillRunRequest):
    return scan.run_scan_api(symbols=req.symbols or [req.symbol, "RELIANCE.NS", "HDFCBANK.NS", "TCS.NS", "INFY.NS"], mode=req.mode)


@app.post("/api/skills/news")
def skill_news(req: SkillRunRequest):
    return news.run_news_api(tickers=req.symbols or [req.symbol, "RELIANCE.NS"])


@app.post("/api/skills/entry")
def skill_entry(req: SkillRunRequest):
    return entry.run_entry_api(symbol=req.symbol, setup=req.setup, interval=req.interval)


@app.post("/api/skills/exit")
def skill_exit(req: SkillRunRequest):
    return exit_skill.run_exit_api(symbol=req.symbol, entry_price=req.entry)


@app.post("/api/skills/timemachine")
def skill_timemachine(req: SkillRunRequest):
    return timemachine.run_timemachine_api(symbol=req.symbol, entry=req.entry, stop=req.stop, target=req.target, replays=5000)


@app.post("/api/skills/risk")
def skill_risk(req: SkillRunRequest):
    q = live_quote_yf(req.symbol)
    e = req.entry or q["price"]
    s = req.stop or round(e * 0.992, 2)
    t = req.target or round(e * 1.016, 2)
    cfg = ticket.read_json(os.path.join(market_service.TRADER_DIR, "config.json"), {})
    order = {"symbol": normalize_nse_symbol(req.symbol), "side": "buy", "qty": 10, "entry": e, "stop": s, "target": t}
    return check.run_risk_api(order, cfg=cfg)


@app.post("/api/skills/budget")
def skill_budget(req: SkillRunRequest):
    q = live_quote_yf(req.symbol)
    e = req.entry or q["price"]
    s = req.stop or round(e * 0.992, 2)
    t = req.target or round(e * 1.016, 2)
    cfg = ticket.read_json(os.path.join(market_service.TRADER_DIR, "config.json"), {})
    return size.run_budget_api({"symbol": req.symbol, "entry": e, "stop": s, "target": t}, cfg=cfg)


@app.post("/api/skills/alerts")
def skill_alerts(req: SkillRunRequest):
    return alerts.run_alerts_api(symbols=req.symbols or [req.symbol, "^NSEI", "^NSEBANK"])


@app.post("/api/skills/analyst")
def skill_analyst(req: SkillRunRequest):
    return facts.run_analyst_api(symbol=req.symbol)


@app.post("/api/skills/insiders")
def skill_insiders(req: SkillRunRequest):
    return ptr.run_insiders_api(symbols=req.symbols or [req.symbol, "RELIANCE.NS", "HDFCBANK.NS", "TCS.NS"])


@app.post("/api/skills/strategy")
def skill_strategy(req: SkillRunRequest):
    q = live_quote_yf(req.symbol)
    e = req.entry or q["price"]
    s = req.stop or round(e * 0.992, 2)
    t = req.target or round(e * 1.016, 2)
    return ticket.build_ticket(req.symbol, f"{normalize_nse_symbol(req.symbol)} SPOT", "BUY", 10, e, s, t, round(e * 1.024, 2))


# ---------------- Portfolio, Trades, Config & Orders ----------------

class ClosePositionRequest(BaseModel):
    trade_id: str
    exit_price: Optional[float] = None


@app.get("/api/performance")
@app.get("/api/pnl")
def get_performance():
    return market_service.get_performance_and_trades(include_broker=True)


@app.post("/api/positions/close")
def close_position(req: ClosePositionRequest):
    try:
        res = ticket.close_paper_position(
            trade_id=req.trade_id,
            exit_price=req.exit_price,
            trades_path=os.path.join(market_service.TRADER_DIR, "trades.json"),
            portfolio_path=os.path.join(market_service.TRADER_DIR, "portfolio.json"),
        )
        return {"closed": res, "pnl_summary": market_service.get_performance_and_trades(include_broker=True)}
    except ticket.TicketError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/config")
def get_config():
    cfg_path = os.path.join(market_service.TRADER_DIR, "config.json")
    return ticket.read_json(cfg_path, {}) or {}


@app.post("/api/config")
def update_config(req: ConfigUpdateRequest):
    cfg_path = os.path.join(market_service.TRADER_DIR, "config.json")
    cfg = ticket.read_json(cfg_path, {}) or {}
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    cfg.update(updates)
    cfg["paper"] = True
    cfg["live_broker_disabled"] = True
    ticket.write_json(cfg_path, cfg)
    return {"ok": True, "config": cfg}


@app.post("/api/orders/place")
def place_order(req: PlaceOrderRequest):
    try:
        return broker_manager.route_order(
            order=req.order,
            approval_reply=req.approval_reply,
            trading_mode=req.trading_mode,
        )
    except ticket.TicketError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------- Autonomous Auto-Pilot Endpoints ----------------

@app.get("/api/autopilot/status")
def autopilot_status():
    return orchestrator.AutoPilotManager.instance().status()


@app.post("/api/autopilot/start")
def autopilot_start(req: AutoPilotStartRequest):
    return orchestrator.AutoPilotManager.instance().start(
        interval_minutes=req.interval_minutes,
        prompt=req.prompt,
        trading_mode=req.trading_mode,
        market_svc=market_service,
    )


@app.post("/api/autopilot/stop")
def autopilot_stop():
    return orchestrator.AutoPilotManager.instance().stop()


# ---------------- Indian Broker Integration Hub Endpoints ----------------

@app.get("/api/brokers/status")
@app.get("/api/broker/status")
def brokers_status():
    return broker_manager.get_broker_status()


@app.post("/api/brokers/configure")
@app.post("/api/broker/connect")
def brokers_configure(req: BrokerConfigRequest):
    try:
        return broker_manager.save_broker_credentials(
            broker=req.broker,
            client_id=req.client_id,
            api_key=req.api_key,
            access_token=req.access_token,
            mpin=req.mpin,
            totp=req.totp,
            auth_mode=req.auth_mode,
            set_active=req.set_active,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/brokers/test")
def brokers_test(req: BrokerConfigRequest):
    if req.client_id or req.api_key or req.access_token or req.mpin or req.totp:
        return broker_manager.save_broker_credentials(
            broker=req.broker,
            client_id=req.client_id,
            api_key=req.api_key,
            access_token=req.access_token,
            mpin=req.mpin,
            totp=req.totp,
            auth_mode=req.auth_mode,
            set_active=req.set_active,
        )
    adapter = broker_manager.get_adapter(req.broker)
    return {"broker": req.broker, "connection": adapter.test_connection(), "status": broker_manager.get_broker_status()}


@app.get("/api/brokers/ltp")
@app.get("/api/broker/ltp")
def brokers_ltp(symbol: str = Query("^NSEI"), broker: Optional[str] = Query(None)):
    adapter = broker_manager.get_adapter(broker)
    return adapter.get_ltp(symbol)


@app.post("/api/chat")
def ai_chat(req: ChatRequest):
    msg = (req.message or "").strip()
    lower = msg.lower()
    sym = req.symbol or market_service.resolve_symbol_from_prompt(msg)

    try:
        if any(k in lower for k in ("news", "headline", "sebi", "rbi", "catalyst")):
            res = news.run_news_api([sym])
            top = res["items"][:3]
            lines = [f"**{res['display_symbol' if 'display_symbol' in res else 'market']} News ({res['sentiment']}):**"]
            for it in top:
                lines.append(f"• [{it['time_ist']}] {it['title']}")
            if not top:
                lines.append("No breaking headlines in the last 72h.")
            return {"reply": "\n".join(lines), "skill_used": "news.py", "data": res}

        if any(k in lower for k in ("insider", "fii", "dii", "bulk", "block", "flow")):
            res = ptr.run_insiders_api([sym, "RELIANCE.NS", "HDFCBANK.NS", "TCS.NS"])
            lines = [f"**NSE Institutional Flows ({res['institutional_bias']}):**"]
            for f in res["fii_dii"][:2]:
                lines.append(f"• {f['category']}: Net ₹{f['net_value_cr']} Cr")
            for sp in res["volume_spikes"][:3]:
                lines.append(f"• {sp['display_symbol']} {sp['price_inr']} ({sp['change_pct']:+.2f}%) | Vol {sp['volume_ratio']}x [{sp['flow_bias']}]")
            return {"reply": "\n".join(lines), "skill_used": "ptr.py", "data": res}

        if any(k in lower for k in ("fundamental", "earnings", "quarter", "pe", "eps", "analyst")):
            res = facts.run_analyst_api(sym)
            lines = [f"**{res['company_name']} ({res['display_symbol']}) Fundamentals:**"]
            for ch in res["changes"]:
                lines.append(f"• {ch}")
            return {"reply": "\n".join(lines), "skill_used": "facts.py", "data": res}

        if any(k in lower for k in ("timemachine", "replay", "monte", "probability", "odds", "backtest")):
            q = live_quote_yf(sym)
            e = q["price"]
            res = timemachine.run_timemachine_api(sym, entry=e, stop=round(e * 0.994, 2), target=round(e * 1.012, 2), replays=5000)
            return {
                "reply": f"**{res['display_symbol']} TimeMachine (5,000 NSE sessions):**\n• {res['verdict']}\n• Green probability: {res['mc']['p_green']*100:.1f}% | Median close: {format_inr(res['mc']['median_close'])}",
                "skill_used": "timemachine.py",
                "data": res,
            }

        if any(k in lower for k in ("scan", "setup", "breakout", "rsi")):
            res = scan.run_scan_api(symbols=[sym, "RELIANCE.NS", "HDFCBANK.NS", "TCS.NS", "ICICIBANK.NS", "SBIN.NS"], mode="daily")
            lines = [f"**NSE Scanner ({res['as_of_ist']}):**"]
            for r in res["top_scanned"][:4]:
                setups = ", ".join(r["setups"]) if r["setups"] else "Trend Watch"
                lines.append(f"• {r['display_symbol']}: {r['price_inr']} ({r['change_pct']:+.2f}%) | RSI {r['rsi']} | {setups}")
            return {"reply": "\n".join(lines), "skill_used": "scan.py", "data": res}

        # Default: run live quote + option chain + entry/exit quick synthesis
        full = market_service.run_full_analysis(prompt=msg, symbol=sym, trading_mode=req.trading_mode)
        sig = full["signal"]
        return {
            "reply": (
                f"**{sig['signal']} — {sig['instrument']} ({sig['confidence']}% Confidence)**\n"
                f"• Spot: {sig['spot_inr']} | Entry: {sig['entry_inr']} | SL: {sig['stop_loss_inr']} | T1: {sig['target1_inr']} | T2: {sig['target2_inr']}\n"
                f"• Sizing: {sig['qty']} qty ({sig['lots']} lot/s) | Capital: {sig['capital_required_inr']} | Risk Check: {sig['risk_verdict']}\n"
                f"• {sig['rationale']}"
            ),
            "skill_used": "11-skill-pipeline",
            "data": sig,
        }
    except Exception as exc:
        return {"reply": f"Unable to complete live NSE query: {exc}", "skill_used": "error", "data": {}}
