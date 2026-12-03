"""Broker Adapters Barrel Module: Paper NSE, DhanHQ v2, Zerodha Kite v3, and Angel One SmartAPI."""

from __future__ import annotations

import os
from typing import Any, Dict, List

from brokers.angelone import AngelOneBrokerAdapter, clean_jwt_token, resolve_angel_symbol
from brokers.base import BrokerAdapter
from brokers.dhan import DhanBrokerAdapter
from brokers.zerodha import KiteBrokerAdapter
from skills import ticket
from skills.india_market import format_inr, live_quote_yf


class PaperBrokerAdapter(BrokerAdapter):
    name = "paper"
    display_name = "NSE Paper Simulator"

    def __init__(self, trader_dir: str) -> None:
        self.trader_dir = trader_dir

    def test_connection(self) -> Dict[str, Any]:
        return {
            "broker": self.name,
            "display_name": self.display_name,
            "connected": True,
            "mode": "PAPER_SIMULATED",
            "message": "Paper simulator connected to live NSE yfinance feed.",
        }

    def get_margin(self) -> Dict[str, Any]:
        pf = ticket.read_json(os.path.join(self.trader_dir, "portfolio.json"), {"cash": 500000.0}) or {}
        cfg = ticket.read_json(os.path.join(self.trader_dir, "config.json"), {"budget": 500000.0}) or {}
        cash = float(pf.get("cash") or cfg.get("budget") or 500000.0)
        return {
            "broker": self.name,
            "available_margin": round(cash, 2),
            "available_margin_inr": format_inr(cash),
            "utilized_margin": 0.0,
            "utilized_margin_inr": "₹0.00",
            "currency": "INR",
        }

    def get_positions(self) -> List[Dict[str, Any]]:
        trades_doc = ticket.read_json(os.path.join(self.trader_dir, "trades.json"), {"trades": []}) or {}
        return [t for t in trades_doc.get("trades", []) if "OPEN" in str(t.get("status", ""))]

    def get_ltp(self, symbol: str) -> Dict[str, Any]:
        q = live_quote_yf(symbol)
        return {
            "broker": self.name,
            "symbol": q["symbol"],
            "display_symbol": q["display_symbol"],
            "ltp": q["price"],
            "ltp_inr": format_inr(q["price"]),
            "change_pct": q["change_pct"],
            "time_ist": q["time_ist"],
            "source": "NSE Paper Live Feed",
        }

    def place_order(self, order: Dict[str, Any], approval_reply: str = "yes", trading_mode: str = "paper") -> Dict[str, Any]:
        return ticket.execute_paper_order(
            order=order,
            approval_reply=approval_reply,
            state_path=os.path.join(self.trader_dir, "state", "broker.json"),
            trades_path=os.path.join(self.trader_dir, "trades.json"),
            config_path=os.path.join(self.trader_dir, "config.json"),
            trading_mode=trading_mode,
        )


__all__ = [
    "AngelOneBrokerAdapter",
    "DhanBrokerAdapter",
    "KiteBrokerAdapter",
    "PaperBrokerAdapter",
    "clean_jwt_token",
    "resolve_angel_symbol",
]
