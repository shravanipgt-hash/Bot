"""Verification tests for PAAVAN ALGO 11 NSE Day Trader skills and FastAPI endpoints."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from main import app
from skills import alerts, check, entry, exit as exit_skill, facts, news, ptr, scan, size, ticket, timemachine
from skills.india_market import format_inr, normalize_nse_symbol

client = TestClient(app)


def test_india_market_normalization_and_inr():
    assert normalize_nse_symbol("NIFTY") == "^NSEI"
    assert normalize_nse_symbol("BANKNIFTY") == "^NSEBANK"
    assert normalize_nse_symbol("FINNIFTY") == "NIFTY_FIN_SERVICE.NS"
    assert normalize_nse_symbol("RELIANCE") == "RELIANCE.NS"
    assert format_inr(125432.5) == "₹1,25,432.50"


def test_health_and_indices():
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["currency"] == "INR"
    assert data["timezone"] == "IST"
    assert data["live_broker_disabled"] is True

    r2 = client.get("/api/market/indices")
    assert r2.status_code == 200
    idx = r2.json()["indices"]
    assert len(idx) >= 3
    nifty = next(x for x in idx if x["name"] == "NIFTY 50")
    assert nifty["price"] is not None and nifty["price"] > 10000


def test_candles_option_chain_heatmap():
    c = client.get("/api/market/candles?symbol=^NSEI&interval=5m")
    assert c.status_code == 200
    cd = c.json()
    assert cd["spot"] > 10000
    assert len(cd["candles"]) > 10

    oc = client.get("/api/market/option-chain?symbol=NIFTY")
    assert oc.status_code == 200
    ocd = oc.json()
    assert ocd["atm_strike"] % 50 == 0
    assert len(ocd["rows"]) >= 7

    hm = client.get("/api/market/heatmap")
    assert hm.status_code == 200
    assert hm.json()["count"] >= 5


def test_all_11_skill_endpoints():
    endpoints = [
        ("/api/skills/scan", {"symbol": "RELIANCE.NS", "mode": "daily"}),
        ("/api/skills/news", {"symbol": "^NSEI"}),
        ("/api/skills/entry", {"symbol": "^NSEI"}),
        ("/api/skills/exit", {"symbol": "^NSEI"}),
        ("/api/skills/timemachine", {"symbol": "^NSEI"}),
        ("/api/skills/risk", {"symbol": "RELIANCE.NS"}),
        ("/api/skills/budget", {"symbol": "^NSEI"}),
        ("/api/skills/alerts", {"symbol": "^NSEI"}),
        ("/api/skills/analyst", {"symbol": "RELIANCE.NS"}),
        ("/api/skills/insiders", {"symbol": "RELIANCE.NS"}),
        ("/api/skills/strategy", {"symbol": "^NSEI"}),
    ]
    for path, payload in endpoints:
        resp = client.post(path, json=payload)
        assert resp.status_code == 200, f"{path} failed: {resp.text}"
        body = resp.json()
        assert body.get("currency") == "INR" or "skill" in body


def test_full_sequential_analysis_and_paper_order():
    resp = client.post("/api/analysis/run", json={
        "prompt": "Analyse NIFTY and find the best options trading opportunity.",
        "trading_mode": "paper",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["agents"]) == 11
    assert all(a["status"] == "Completed" for a in data["agents"]), data["agents"]
    # Verify genuine quantitative calculations on every single one of the 11 agents (no 0.00s stubs)
    for a in data["agents"]:
        assert a["latency"] != "0.00s", f"{a['name']} returned 0.00s stub latency"
        assert a.get("confidence", 0) > 0, f"{a['name']} missing confidence"
        assert len(a.get("reasoning") or []) > 0, f"{a['name']} missing reasoning"
        assert len(a.get("metrics") or {}) > 0, f"{a['name']} missing quantitative metrics"
    assert len(data.get("handoff_logs") or []) == 11

    sig = data["signal"]
    assert sig["spot"] > 10000
    assert sig["entry"] > 0
    assert sig["stop_loss"] < sig["entry"] < sig["target1"]
    assert "greeks" in sig and "charges" in sig

    # Approval rejection without 'yes'
    bad = client.post("/api/orders/place", json={
        "order": sig["order"],
        "approval_reply": "maybe",
        "trading_mode": "paper",
    })
    assert bad.status_code == 400


def test_broker_hub_and_autopilot_endpoints(tmp_path, monkeypatch):
    from brokers import manager as broker_manager
    test_env = tmp_path / ".env"
    test_env.write_text("ENABLE_LIVE_BROKER_ORDERS=false\nACTIVE_BROKER=paper\n", encoding="utf-8")
    monkeypatch.setattr(broker_manager, "ENV_PATH", str(test_env))
    for k in broker_manager.ENV_KEYS:
        monkeypatch.delenv(k, raising=False)

    st = client.get("/api/brokers/status")
    assert st.status_code == 200
    sd = st.json()
    assert sd["active_broker"] == "paper"
    assert sd["connected"] is True
    assert sd["enable_live_broker_orders"] is False

    # Test Dhan/Kite/Angel connection test with empty creds returns structured connected=False cleanly
    for br in ("dhan", "kite", "angelone"):
        tr = client.post("/api/brokers/test", json={"broker": br})
        assert tr.status_code == 200
        assert tr.json()["connection"]["connected"] is False

    ltp = client.get("/api/brokers/ltp?symbol=^NSEI&broker=paper")
    assert ltp.status_code == 200
    assert ltp.json()["ltp"] > 10000

    # Test Auto-Pilot status, start, stop
    ap0 = client.get("/api/autopilot/status")
    assert ap0.status_code == 200
    ap_start = client.post("/api/autopilot/start", json={"interval_minutes": 5, "prompt": "Analyse NIFTY", "trading_mode": "paper"})
    assert ap_start.status_code == 200
    assert ap_start.json()["enabled"] is True
    ap_stop = client.post("/api/autopilot/stop")
    assert ap_stop.status_code == 200
    assert ap_stop.json()["enabled"] is False


def test_ceo_option_chain_scanner_trainer():
    # Verify Option Chain engine & 2026 lot sizes
    oc_nifty = client.get("/api/option-chain?symbol=NIFTY")
    assert oc_nifty.status_code == 200
    nd = oc_nifty.json()
    assert nd["lot_size"] == 65
    assert len(nd["rows"]) == 31
    assert nd["pcr"] > 0
    assert nd["max_pain"] > 0
    assert nd["resistance"] > 0
    assert nd["support"] > 0
    assert len(nd["expiries"]) >= 1
    atm_row = nd["rows"][len(nd["rows"]) // 2]
    for side in ("ce", "pe"):
        for g in ("delta", "gamma", "theta", "vega", "iv"):
            assert f"{side}_{g}" in atm_row

    oc_bnk = client.get("/api/option-chain?symbol=BANKNIFTY")
    assert oc_bnk.status_code == 200
    assert oc_bnk.json()["lot_size"] == 30

    oc_fin = client.get("/api/option-chain?symbol=FINNIFTY")
    assert oc_fin.status_code == 200
    assert oc_fin.json()["lot_size"] == 60

    # Verify CEO status & single CEO cycle
    ceo_st = client.get("/api/ceo/status")
    assert ceo_st.status_code == 200

    ceo_run = client.post("/api/ceo/run-cycle", json={
        "prompt": "Analyse NIFTY option chain and top NSE setups",
        "symbol": "^NSEI",
        "trading_mode": "paper",
    })
    assert ceo_run.status_code == 200
    cr = ceo_run.json()
    assert "executive_thesis" in cr and len(cr["executive_thesis"]) > 10
    assert cr["ceo_conviction"] >= 50.0
    agents = cr["latest_pipeline"]["agents"]
    assert len(agents) == 11
    for a in agents:
        assert a["latency"] != "0.00s"
        assert a["vote"] in ("BULLISH", "BEARISH", "PASS", "NEUTRAL")
        assert "accuracy_pct" in a

    # Verify Scanner Top NSE Universe & Trainer Weights
    sc = client.get("/api/scanner/top?limit=50")
    assert sc.status_code == 200
    sd = sc.json()
    assert "top_best_trades" in sd and len(sd["top_best_trades"]) >= 1

    tr = client.get("/api/trainer/weights")
    assert tr.status_code == 200
    td = tr.json()
    assert "weights" in td and len(td["weights"]) == 11


def test_overhaul_broker_auth_mapping_multistock_ceo_and_quant_skills(tmp_path, monkeypatch):
    from brokers import manager as broker_manager
    from brokers.angelone import clean_jwt_token, resolve_angel_symbol

    test_env = tmp_path / ".env"
    test_env.write_text("ENABLE_LIVE_BROKER_ORDERS=false\nACTIVE_BROKER=paper\n", encoding="utf-8")
    monkeypatch.setattr(broker_manager, "ENV_PATH", str(test_env))
    for k in broker_manager.ENV_KEYS:
        monkeypatch.delenv(k, raising=False)

    # 1. Angel One JWT cleaner & Symbol Mapping
    assert clean_jwt_token("  Bearer  bearer  eyJabc.def.ghi\n ") == "eyJabc.def.ghi"
    nifty_map = resolve_angel_symbol("^NSEI")
    assert nifty_map["tradingsymbol"] == "Nifty 50" and nifty_map["symboltoken"] == "99926000"
    bnk_map = resolve_angel_symbol("BANKNIFTY")
    assert bnk_map["tradingsymbol"] == "Nifty Bank" and bnk_map["symboltoken"] == "99926009"
    rel_map = resolve_angel_symbol("RELIANCE.NS")
    assert rel_map["tradingsymbol"] == "RELIANCE-EQ" and rel_map["symboltoken"] == "2885"

    # 2. Alias endpoints: /api/broker/connect, /api/broker/ltp, /api/skills/scan, /api/ceo/cycle
    bad_auto = client.post("/api/broker/connect", json={
        "broker": "angelone",
        "client_id": "TEST123",
        "api_key": "KEY123",
        "mpin": "1234",
        "totp": "123",
        "auth_mode": "auto_login",
        "set_active": False,
    })
    assert bad_auto.status_code == 200
    assert bad_auto.json()["connection"]["connected"] is False
    assert "6-digit" in bad_auto.json()["connection"]["message"]

    # Reset / ensure paper mode remains active
    con_p = client.post("/api/broker/connect", json={"broker": "paper", "set_active": True})
    assert con_p.status_code == 200 and con_p.json()["connection"]["connected"] is True

    ltp_resp = client.get("/api/broker/ltp?symbol=^NSEI&broker=angelone")
    assert ltp_resp.status_code == 200
    assert ltp_resp.json()["ltp"] > 10000
    assert ltp_resp.json()["angel_symboltoken"] == "99926000"

    sc_get = client.get("/api/skills/scan?limit=40")
    assert sc_get.status_code == 200
    assert len(sc_get.json()["top_best_trades"]) >= 1

    # 3. Quantitative metrics in size.py, check.py, ticket.py (no empty stubs)
    b_res = client.post("/api/skills/budget", json={"symbol": "^NSEI"}).json()
    assert b_res["lot_size"] == 65
    assert b_res["metrics"]["realized_vol_pct"] > 0
    assert b_res["metrics"]["atm_iv_pct"] > 0

    r_res = client.post("/api/skills/risk", json={"symbol": "^NSEI"}).json()
    assert r_res["lot_size"] == 65
    assert "cvar_95_inr" in r_res["metrics"]

    s_res = client.post("/api/skills/strategy", json={"symbol": "^NSEI"}).json()
    assert s_res["lot_size"] == 65
    assert s_res["metrics"]["realized_vol_pct"] > 0

    # 4. Multi-Stock CEO Rotation populates trade_queue with diverse NSE stocks/indices
    c1 = client.post("/api/ceo/cycle", json={}).json()
    assert len(c1.get("trade_queue", [])) >= 2
    syms_in_queue = {q["display_symbol"] for q in c1["trade_queue"]}
    assert len(syms_in_queue) >= 2


def test_pnl_endpoint_close_position_and_full_universe_scan(tmp_path):
    # 1. Live /api/pnl telemetry
    pnl = client.get("/api/pnl")
    assert pnl.status_code == 200
    pd = pnl.json()
    for k in ("realized_pnl", "unrealized_pnl", "total_pnl", "win_rate_pct", "total_trades", "open_positions", "broker_positions", "broker_holdings"):
        assert k in pd

    # 2. Isolated close_paper_position check with brokerage + STT + 0.05% slippage deduction
    t_file = tmp_path / "trades.json"
    p_file = tmp_path / "portfolio.json"
    t_file.write_text(
        '{"initial_capital": 500000.0, "trades": [{"id": "TEST-OPEN-1", "symbol": "RELIANCE.NS", "instrument": "RELIANCE NSE EQ", "type": "BUY", "qty": 10, "entry": 1300.0, "pnl": 0.0, "status": "OPEN (PAPER)"}]}',
        encoding="utf-8",
    )
    p_file.write_text('{"cash": 500000.0, "initial_capital": 500000.0}', encoding="utf-8")
    cl = ticket.close_paper_position("TEST-OPEN-1", exit_price=1350.0, trades_path=str(t_file), portfolio_path=str(p_file))
    assert cl["ok"] is True
    assert cl["gross_pnl"] == 500.0
    assert cl["slippage"] > 0 and cl["charges"] > 0
    assert cl["pnl"] < 500.0

    # 3. CEO IST schedule detection & 1% Max Risk / Budget PASS vote
    import ceo_agent
    import datetime as _dt
    assert ceo_agent.detect_ceo_schedule(_dt.datetime(2026, 12, 3, 9, 20))[2:] == ("ORB_OBSERVATION", False)
    assert ceo_agent.detect_ceo_schedule(_dt.datetime(2026, 12, 3, 10, 15))[2:] == ("LIVE_EXECUTION", True)
    assert ceo_agent.detect_ceo_schedule(_dt.datetime(2026, 12, 3, 15, 18))[2:] == ("AUTO_SQUAREOFF", False)
    assert ceo_agent.detect_ceo_schedule(_dt.datetime(2026, 12, 3, 21, 0))[2:] == ("OVERNIGHT_RESEARCH", False)

    # 4. Full NSE Universe Scanner (200+ requested symbols -> >=100 scanned)
    sc = client.get("/api/skills/scan?limit=220")
    assert sc.status_code == 200
    sd = sc.json()
    assert sd["counts"]["scanned"] >= 100
    top1 = sd["top_best_trades"][0]
    assert top1["rank"] == 1 and "setup_pattern" in top1 and "conviction" in top1



