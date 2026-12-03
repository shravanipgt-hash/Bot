"""Broker Hub Manager: .env persistence, Auto-Login / JWT auth, margin telemetry & kill-switch."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from brokers.adapters import (
    AngelOneBrokerAdapter,
    DhanBrokerAdapter,
    KiteBrokerAdapter,
    PaperBrokerAdapter,
    clean_jwt_token,
)
from skills import check, ticket

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(BASE_DIR, ".env")
TRADER_DIR = os.path.join(BASE_DIR, "trader")

ENV_KEYS = (
    "ENABLE_LIVE_BROKER_ORDERS",
    "ACTIVE_BROKER",
    "DHAN_CLIENT_ID",
    "DHAN_ACCESS_TOKEN",
    "KITE_API_KEY",
    "KITE_ACCESS_TOKEN",
    "ANGEL_API_KEY",
    "ANGEL_CLIENT_ID",
    "ANGEL_ACCESS_TOKEN",
    "ANGEL_REFRESH_TOKEN",
    "ANGEL_FEED_TOKEN",
)


def _read_env() -> Dict[str, str]:
    vals: Dict[str, str] = {}
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                vals[k.strip()] = v.strip()
    for k in ENV_KEYS:
        if os.environ.get(k) is not None:
            vals[k] = os.environ[k]
    return vals


def _write_env(updates: Dict[str, str]) -> Dict[str, str]:
    cur = _read_env()
    for k, v in updates.items():
        if v is not None:
            cleaned = str(v).strip()
            if k == "ANGEL_ACCESS_TOKEN":
                cleaned = clean_jwt_token(cleaned)
            cur[k] = cleaned
            os.environ[k] = cleaned
    lines = [
        "# PAAVAN ALGO — Broker & Safety Configuration (never commit)",
        f"ENABLE_LIVE_BROKER_ORDERS={cur.get('ENABLE_LIVE_BROKER_ORDERS', 'false')}",
        f"ACTIVE_BROKER={cur.get('ACTIVE_BROKER', 'paper')}",
        f"DHAN_CLIENT_ID={cur.get('DHAN_CLIENT_ID', '')}",
        f"DHAN_ACCESS_TOKEN={cur.get('DHAN_ACCESS_TOKEN', '')}",
        f"KITE_API_KEY={cur.get('KITE_API_KEY', '')}",
        f"KITE_ACCESS_TOKEN={cur.get('KITE_ACCESS_TOKEN', '')}",
        f"ANGEL_API_KEY={cur.get('ANGEL_API_KEY', '')}",
        f"ANGEL_CLIENT_ID={cur.get('ANGEL_CLIENT_ID', '')}",
        f"ANGEL_ACCESS_TOKEN={cur.get('ANGEL_ACCESS_TOKEN', '')}",
        f"ANGEL_REFRESH_TOKEN={cur.get('ANGEL_REFRESH_TOKEN', '')}",
        f"ANGEL_FEED_TOKEN={cur.get('ANGEL_FEED_TOKEN', '')}",
    ]
    with open(ENV_PATH, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    try:
        os.chmod(ENV_PATH, 0o600)
    except Exception:
        pass
    return cur


def _mask(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 6:
        return "***"
    return secret[:3] + "..." + secret[-3:]


def get_adapter(broker_name: Optional[str] = None):
    env = _read_env()
    name = (broker_name or env.get("ACTIVE_BROKER") or "paper").lower()
    if name == "dhan":
        return DhanBrokerAdapter(env.get("DHAN_CLIENT_ID", ""), env.get("DHAN_ACCESS_TOKEN", ""))
    if name == "kite":
        return KiteBrokerAdapter(env.get("KITE_API_KEY", ""), env.get("KITE_ACCESS_TOKEN", ""))
    if name == "angelone":
        return AngelOneBrokerAdapter(
            env.get("ANGEL_API_KEY", ""), env.get("ANGEL_CLIENT_ID", ""), env.get("ANGEL_ACCESS_TOKEN", "")
        )
    return PaperBrokerAdapter(TRADER_DIR)


def is_live_order_enabled() -> bool:
    env = _read_env()
    return env.get("ENABLE_LIVE_BROKER_ORDERS", "false").lower() == "true"


def get_broker_status() -> Dict[str, Any]:
    env = _read_env()
    active = (env.get("ACTIVE_BROKER") or "paper").lower()
    adapter = get_adapter(active)
    conn = adapter.test_connection()
    margin = adapter.get_margin() if conn.get("connected") else {"available_margin": 0.0, "available_margin_inr": "₹0.00"}
    positions = adapter.get_positions() if conn.get("connected") else []
    paper_margin = PaperBrokerAdapter(TRADER_DIR).get_margin()

    return {
        "active_broker": active,
        "display_name": adapter.display_name,
        "connected": bool(conn.get("connected")),
        "connection_message": conn.get("message"),
        "profile_name": conn.get("profile_name"),
        "enable_live_broker_orders": is_live_order_enabled(),
        "margin": margin if conn.get("connected") else paper_margin,
        "positions": positions,
        "configured": {
            "dhan": {
                "has_credentials": bool(env.get("DHAN_CLIENT_ID") and env.get("DHAN_ACCESS_TOKEN")),
                "client_id": env.get("DHAN_CLIENT_ID", ""),
                "token_masked": _mask(env.get("DHAN_ACCESS_TOKEN", "")),
            },
            "kite": {
                "has_credentials": bool(env.get("KITE_API_KEY") and env.get("KITE_ACCESS_TOKEN")),
                "api_key_masked": _mask(env.get("KITE_API_KEY", "")),
                "token_masked": _mask(env.get("KITE_ACCESS_TOKEN", "")),
            },
            "angelone": {
                "has_credentials": bool(env.get("ANGEL_API_KEY") and env.get("ANGEL_ACCESS_TOKEN")),
                "client_id": env.get("ANGEL_CLIENT_ID", ""),
                "api_key_masked": _mask(env.get("ANGEL_API_KEY", "")),
                "token_masked": _mask(env.get("ANGEL_ACCESS_TOKEN", "")),
            },
        },
    }


def save_broker_credentials(
    broker: str,
    client_id: Optional[str] = None,
    api_key: Optional[str] = None,
    access_token: Optional[str] = None,
    mpin: Optional[str] = None,
    totp: Optional[str] = None,
    auth_mode: Optional[str] = None,
    set_active: bool = True,
) -> Dict[str, Any]:
    b = (broker or "paper").strip().lower()
    env = _read_env()
    updates: Dict[str, str] = {}

    if b == "dhan":
        if client_id is not None:
            updates["DHAN_CLIENT_ID"] = client_id
        if access_token is not None:
            updates["DHAN_ACCESS_TOKEN"] = access_token
    elif b == "kite":
        if api_key is not None:
            updates["KITE_API_KEY"] = api_key
        if access_token is not None:
            updates["KITE_ACCESS_TOKEN"] = access_token
    elif b == "angelone":
        use_cid = client_id if client_id is not None else env.get("ANGEL_CLIENT_ID", "")
        use_key = api_key if api_key is not None else env.get("ANGEL_API_KEY", "")
        if api_key is not None:
            updates["ANGEL_API_KEY"] = use_key
        if client_id is not None:
            updates["ANGEL_CLIENT_ID"] = use_cid.strip().upper()

        mode = (auth_mode or ("auto_login" if (mpin or totp) else "jwt")).lower()
        if mode == "auto_login":
            login_res = AngelOneBrokerAdapter.login_with_mpin(
                client_id=use_cid,
                api_key=use_key,
                mpin=mpin or "",
                totp=totp or "",
            )
            if not login_res.get("ok"):
                if updates and set_active:
                    updates["ACTIVE_BROKER"] = b
                if updates:
                    _write_env(updates)
                return {
                    "saved": False,
                    "broker": b,
                    "connection": {
                        "broker": b,
                        "display_name": AngelOneBrokerAdapter.display_name,
                        "connected": False,
                        "http_status": login_res.get("http_status", 0),
                        "message": login_res.get("message", "Angel One Auto-Login failed."),
                    },
                    "status": get_broker_status(),
                }
            updates["ANGEL_ACCESS_TOKEN"] = login_res["jwt_token"]
            updates["ANGEL_REFRESH_TOKEN"] = login_res.get("refresh_token", "")
            updates["ANGEL_FEED_TOKEN"] = login_res.get("feed_token", "")
        elif access_token is not None:
            updates["ANGEL_ACCESS_TOKEN"] = clean_jwt_token(access_token)
    elif b == "paper":
        pass
    else:
        raise ValueError(f"Unsupported broker: {broker}")

    if set_active:
        updates["ACTIVE_BROKER"] = b
    _write_env(updates)
    adapter = get_adapter(b)
    conn = adapter.test_connection()
    return {"saved": True, "broker": b, "connection": conn, "status": get_broker_status()}


def route_order(order: Dict[str, Any], approval_reply: str, trading_mode: str = "paper") -> Dict[str, Any]:
    """Enforce Risk Manager, Daily Kill-Switch, Explicit Approval, and Live Env Gate."""
    ok, why = ticket.parse_yes(approval_reply, order)
    if not ok:
        raise ticket.TicketError(why)

    cfg = ticket.read_json(os.path.join(TRADER_DIR, "config.json"), {}) or {}
    state = ticket.read_json(os.path.join(TRADER_DIR, "state", "broker.json"), {"orders": []}) or {"orders": []}
    risk_res = check.check_orders([order], cfg=cfg, state=state)
    if risk_res.get("kill_switch_active"):
        raise ticket.TicketError("KILL-SWITCH ACTIVE: Daily max-loss cap reached. Order blocked.")
    if risk_res["block"] > 0:
        raise ticket.TicketError("Blocked by Risk Manager: " + "; ".join(risk_res["results"][0]["reasons"]))

    env = _read_env()
    active_broker = (env.get("ACTIVE_BROKER") or "paper").lower()

    # Safety Gate: Paper mode OR ENABLE_LIVE_BROKER_ORDERS=false routes strictly to Paper simulator
    if trading_mode != "live" or not is_live_order_enabled() or active_broker == "paper":
        paper = PaperBrokerAdapter(TRADER_DIR)
        res = paper.place_order(order, approval_reply=approval_reply, trading_mode=trading_mode)
        if trading_mode == "live" and not is_live_order_enabled():
            res["message"] += " (Safety gate: ENABLE_LIVE_BROKER_ORDERS=false in .env)"
        return res

    # Live Broker Routing (only unlocked if ENABLE_LIVE_BROKER_ORDERS=true & trading_mode=live)
    adapter = get_adapter(active_broker)
    conn = adapter.test_connection()
    if not conn.get("connected"):
        raise ticket.TicketError(f"Live broker {adapter.display_name} not connected: {conn.get('message')}")
    live_res = adapter.place_order(order)
    return {
        "ok": True,
        "order_id": live_res.get("order_id"),
        "mode": f"LIVE_{active_broker.upper()}",
        "live_broker_disabled": False,
        "message": f"Order routed via {adapter.display_name} (ID: {live_res.get('order_id')})",
        "record": live_res,
    }
