"""DhanHQ v2 Broker Adapter (Fund Limit Margin, Positions, Live Quotes & Option Chain)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from brokers.base import BrokerAdapter, http_json
from skills.india_market import bare_nse_symbol, format_inr, live_quote_yf, normalize_nse_symbol

DHAN_INDEX_SECURITY_IDS: Dict[str, tuple[int, str]] = {
    "^NSEI": (13, "IDX_I"),
    "NIFTY": (13, "IDX_I"),
    "^NSEBANK": (25, "IDX_I"),
    "BANKNIFTY": (25, "IDX_I"),
    "NIFTY_FIN_SERVICE.NS": (27, "IDX_I"),
    "FINNIFTY": (27, "IDX_I"),
    "^NSEMDCP50": (442, "IDX_I"),
    "MIDCPNIFTY": (442, "IDX_I"),
}


class DhanBrokerAdapter(BrokerAdapter):
    name = "dhan"
    display_name = "DhanHQ (v2)"
    BASE_URL = "https://api.dhan.co/v2"

    def __init__(self, client_id: str, access_token: str) -> None:
        self.client_id = (client_id or "").strip()
        self.access_token = (access_token or "").strip()

    def _headers(self) -> Dict[str, str]:
        return {
            "access-token": self.access_token,
            "client-id": self.client_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def test_connection(self) -> Dict[str, Any]:
        if not self.client_id or not self.access_token:
            return {
                "broker": self.name,
                "display_name": self.display_name,
                "connected": False,
                "message": "Dhan Client ID & Access Token are required.",
            }
        code, body = http_json("GET", f"{self.BASE_URL}/fundlimit", self._headers(), timeout=10)
        ok = (
            code == 200
            and isinstance(body, dict)
            and any(k in body for k in ("availabelBalance", "availableBalance", "sodLimit", "dhanClientId"))
        )
        if ok:
            avail = float(body.get("availabelBalance") or body.get("availableBalance") or 0.0)
            return {
                "broker": self.name,
                "display_name": self.display_name,
                "connected": True,
                "http_status": code,
                "client_id": body.get("dhanClientId") or self.client_id,
                "message": f"Connected to DhanHQ v2 ({self.client_id}) | Margin: {format_inr(avail)}",
            }

        err_msg = (body.get("errorMessage") or body.get("errorCode") or body.get("error") or str(body)) if isinstance(body, dict) else str(body)
        hint = " Generate a fresh Dhan v2 Access Token from web.dhan.co -> My Profile -> DhanHQ Trading APIs." if code in (401, 403) else ""
        return {
            "broker": self.name,
            "display_name": self.display_name,
            "connected": False,
            "http_status": code,
            "message": f"DhanHQ auth failed (HTTP {code}): {err_msg}.{hint}".strip(),
        }

    def get_margin(self) -> Dict[str, Any]:
        if not self.client_id or not self.access_token:
            return {"broker": self.name, "available_margin": 0.0, "available_margin_inr": "₹0.00", "error": "Not configured"}
        code, body = http_json("GET", f"{self.BASE_URL}/fundlimit", self._headers(), timeout=10)
        if code != 200 or not isinstance(body, dict):
            return {"broker": self.name, "available_margin": 0.0, "available_margin_inr": "₹0.00", "error": f"HTTP {code}"}
        avail = float(body.get("availabelBalance") or body.get("availableBalance") or 0.0)
        util = float(body.get("utilizedAmount") or 0.0)
        return {
            "broker": self.name,
            "available_margin": round(avail, 2),
            "available_margin_inr": format_inr(avail),
            "utilized_margin": round(util, 2),
            "utilized_margin_inr": format_inr(util),
            "currency": "INR",
        }

    def get_positions(self) -> List[Dict[str, Any]]:
        if not self.client_id or not self.access_token:
            return []
        code, body = http_json("GET", f"{self.BASE_URL}/positions", self._headers(), timeout=10)
        if code == 200 and isinstance(body, list):
            return body
        return []

    def get_option_chain(self, symbol: str = "NIFTY", expiry: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Query DhanHQ v2 Live Option Chain API when credentials are present."""
        if not self.client_id or not self.access_token:
            return None
        norm = normalize_nse_symbol(symbol)
        if norm not in DHAN_INDEX_SECURITY_IDS:
            return None
        scrip, seg = DHAN_INDEX_SECURITY_IDS[norm]
        payload: Dict[str, Any] = {"UnderlyingScrip": scrip, "UnderlyingSeg": seg}
        if expiry:
            payload["Expiry"] = expiry
        code, body = http_json("POST", f"{self.BASE_URL}/optionchain", self._headers(), payload=payload, timeout=10)
        if code == 200 and isinstance(body, dict) and body.get("data"):
            return body["data"]
        return None

    def get_ltp(self, symbol: str) -> Dict[str, Any]:
        norm = normalize_nse_symbol(symbol)
        broker_diag: Optional[str] = None
        if self.client_id and self.access_token and norm in DHAN_INDEX_SECURITY_IDS:
            scrip, seg = DHAN_INDEX_SECURITY_IDS[norm]
            code, body = http_json(
                "POST",
                f"{self.BASE_URL}/marketfeed/ltp",
                self._headers(),
                payload={seg: [scrip]},
                timeout=10,
            )
            if code == 200 and isinstance(body, dict) and body.get("status") == "success":
                seg_map = (body.get("data") or {}).get(seg) or {}
                item = seg_map.get(str(scrip))
                if item and item.get("last_price"):
                    p = float(item["last_price"])
                    return {
                        "broker": self.name,
                        "symbol": norm,
                        "display_symbol": bare_nse_symbol(norm),
                        "ltp": round(p, 2),
                        "ltp_inr": format_inr(p),
                        "source": "DhanHQ v2 Live MarketFeed",
                    }
            broker_diag = f"Dhan MarketFeed HTTP {code}: {(body.get('errorMessage') if isinstance(body, dict) else body)}"

        q = live_quote_yf(symbol)
        return {
            "broker": self.name,
            "symbol": q["symbol"],
            "display_symbol": q["display_symbol"],
            "ltp": q["price"],
            "ltp_inr": format_inr(q["price"]),
            "source": "NSE Live Feed",
            "broker_diagnostic": broker_diag,
        }

    def place_order(self, order: Dict[str, Any]) -> Dict[str, Any]:
        payload = {
            "dhanClientId": self.client_id,
            "transactionType": str(order.get("side", "BUY")).upper(),
            "exchangeSegment": "NSE_FNO",
            "productType": "INTRADAY",
            "orderType": "LIMIT" if order.get("limit_price") else "MARKET",
            "validity": "DAY",
            "tradingSymbol": order.get("instrument") or bare_nse_symbol(order.get("symbol", "")),
            "quantity": int(order.get("qty") or 1),
            "price": float(order.get("limit_price") or 0),
        }
        code, body = http_json("POST", f"{self.BASE_URL}/orders", self._headers(), payload=payload, timeout=10)
        if code in (200, 201):
            return {"ok": True, "broker": self.name, "order_id": body.get("orderId", "DHAN-ORDER"), "raw": body}
        raise RuntimeError(f"DhanHQ order error (HTTP {code}): {body}")
