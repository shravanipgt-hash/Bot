"""Zerodha Kite Connect v3 Broker Adapter (Profile, Real Margins, Mapped LTP Quotes)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from brokers.base import BrokerAdapter, http_json
from skills.india_market import bare_nse_symbol, format_inr, live_quote_yf, normalize_nse_symbol

KITE_SYMBOL_MAP: Dict[str, str] = {
    "^NSEI": "NSE:NIFTY 50",
    "NIFTY": "NSE:NIFTY 50",
    "^NSEBANK": "NSE:NIFTY BANK",
    "BANKNIFTY": "NSE:NIFTY BANK",
    "NIFTY_FIN_SERVICE.NS": "NSE:NIFTY FIN SERVICE",
    "FINNIFTY": "NSE:NIFTY FIN SERVICE",
    "^NSEMDCP50": "NSE:NIFTY MID SELECT",
    "MIDCPNIFTY": "NSE:NIFTY MID SELECT",
}


class KiteBrokerAdapter(BrokerAdapter):
    name = "kite"
    display_name = "Zerodha Kite Connect"
    BASE_URL = "https://api.kite.trade"

    def __init__(self, api_key: str, access_token: str) -> None:
        self.api_key = (api_key or "").strip()
        self.access_token = (access_token or "").strip()

    def _headers(self) -> Dict[str, str]:
        return {
            "X-Kite-Version": "3",
            "Authorization": f"token {self.api_key}:{self.access_token}",
        }

    def test_connection(self) -> Dict[str, Any]:
        if not self.api_key or not self.access_token:
            return {
                "broker": self.name,
                "display_name": self.display_name,
                "connected": False,
                "message": "Zerodha Kite API Key & Access Token are required.",
            }
        # 1. Verify profile (/user/profile)
        p_code, p_body = http_json("GET", f"{self.BASE_URL}/user/profile", self._headers(), timeout=10)
        p_ok = p_code == 200 and isinstance(p_body, dict) and p_body.get("status") == "success"
        # 2. Fetch live margins (/user/margins)
        m_code, m_body = http_json("GET", f"{self.BASE_URL}/user/margins", self._headers(), timeout=10)
        m_ok = m_code == 200 and isinstance(m_body, dict) and m_body.get("status") == "success"

        if p_ok or m_ok:
            pdata = (p_body.get("data") or {}) if isinstance(p_body, dict) else {}
            user_label = pdata.get("user_name") or pdata.get("user_id") or "Kite User"
            eq = ((m_body.get("data") or {}).get("equity") or {}) if isinstance(m_body, dict) else {}
            avail = float((eq.get("available") or {}).get("live_balance") or eq.get("net") or 0.0)
            return {
                "broker": self.name,
                "display_name": self.display_name,
                "connected": True,
                "http_status": p_code if p_ok else m_code,
                "profile_name": user_label,
                "client_id": pdata.get("user_id") or "",
                "message": f"Connected to Zerodha Kite ({user_label}) | Margin: {format_inr(avail)}",
            }

        err = p_body if isinstance(p_body, dict) else {}
        err_msg = err.get("message") or err.get("error") or "Invalid Kite session"
        hint = " Note: Zerodha Kite access_token expires daily at 06:00 IST — regenerate via Kite login flow." if p_code in (401, 403) else ""
        return {
            "broker": self.name,
            "display_name": self.display_name,
            "connected": False,
            "http_status": p_code or m_code,
            "message": f"Kite auth failed (HTTP {p_code or m_code}): {err_msg}.{hint}".strip(),
        }

    def get_margin(self) -> Dict[str, Any]:
        if not self.api_key or not self.access_token:
            return {"broker": self.name, "available_margin": 0.0, "available_margin_inr": "₹0.00", "error": "Not configured"}
        code, body = http_json("GET", f"{self.BASE_URL}/user/margins", self._headers(), timeout=10)
        if code != 200 or not isinstance(body, dict) or body.get("status") != "success":
            return {"broker": self.name, "available_margin": 0.0, "available_margin_inr": "₹0.00", "error": f"HTTP {code}"}
        eq = ((body.get("data") or {}).get("equity") or {})
        avail = float((eq.get("available") or {}).get("live_balance") or eq.get("net") or 0.0)
        util = float((eq.get("utilised") or {}).get("debits") or 0.0)
        return {
            "broker": self.name,
            "available_margin": round(avail, 2),
            "available_margin_inr": format_inr(avail),
            "utilized_margin": round(util, 2),
            "utilized_margin_inr": format_inr(util),
            "currency": "INR",
        }

    def get_positions(self) -> List[Dict[str, Any]]:
        if not self.api_key or not self.access_token:
            return []
        code, body = http_json("GET", f"{self.BASE_URL}/portfolio/positions", self._headers(), timeout=10)
        if code == 200 and isinstance(body, dict):
            return ((body.get("data") or {}).get("net") or [])
        return []

    def get_ltp(self, symbol: str) -> Dict[str, Any]:
        norm = normalize_nse_symbol(symbol)
        kite_inst = KITE_SYMBOL_MAP.get(norm) or KITE_SYMBOL_MAP.get(symbol.upper()) or f"NSE:{bare_nse_symbol(norm)}"
        broker_diag: Optional[str] = None
        if self.api_key and self.access_token:
            import urllib.parse
            q_inst = urllib.parse.quote(kite_inst, safe=":")
            code, body = http_json("GET", f"{self.BASE_URL}/quote/ltp?i={q_inst}", self._headers(), timeout=10)
            if code == 200 and isinstance(body, dict) and body.get("status") == "success":
                item = (body.get("data") or {}).get(kite_inst)
                if item and item.get("last_price"):
                    p = float(item["last_price"])
                    return {
                        "broker": self.name,
                        "symbol": norm,
                        "display_symbol": kite_inst,
                        "ltp": round(p, 2),
                        "ltp_inr": format_inr(p),
                        "source": "Zerodha Kite Live LTP",
                    }
            broker_diag = f"Kite LTP ({kite_inst}) HTTP {code}: {(body.get('message') if isinstance(body, dict) else body)}"

        q = live_quote_yf(symbol)
        return {
            "broker": self.name,
            "symbol": q["symbol"],
            "display_symbol": q["display_symbol"],
            "ltp": q["price"],
            "ltp_inr": format_inr(q["price"]),
            "source": f"NSE Live Feed (Mapped: {kite_inst})",
            "broker_diagnostic": broker_diag,
        }

    def place_order(self, order: Dict[str, Any]) -> Dict[str, Any]:
        payload = {
            "exchange": "NFO" if "CE" in str(order.get("instrument", "")) or "PE" in str(order.get("instrument", "")) else "NSE",
            "tradingsymbol": order.get("instrument") or bare_nse_symbol(order.get("symbol", "")),
            "transaction_type": str(order.get("side", "BUY")).upper(),
            "quantity": int(order.get("qty") or 1),
            "product": "MIS",
            "order_type": "LIMIT" if order.get("limit_price") else "MARKET",
            "price": float(order.get("limit_price") or 0),
        }
        code, body = http_json("POST", f"{self.BASE_URL}/orders/regular", self._headers(), payload=payload, timeout=10)
        if code == 200 and isinstance(body, dict) and body.get("status") == "success":
            return {"ok": True, "broker": self.name, "order_id": (body.get("data") or {}).get("order_id"), "raw": body}
        raise RuntimeError(f"Kite order error (HTTP {code}): {body}")
