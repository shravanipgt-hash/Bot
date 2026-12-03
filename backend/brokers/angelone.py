"""Angel One SmartAPI Broker Adapter (Auto-Login, Direct JWT, Scrip Master & Batch Exchange Quotes)."""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional

from brokers.base import BrokerAdapter, http_json
from skills.india_market import bare_nse_symbol, format_inr, live_quote_yf, normalize_nse_symbol

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIP_MASTER_PATH = os.path.join(BASE_DIR, "data", "scrip_master.json")
SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"

STATIC_ANGEL_SYMBOLS: Dict[str, Dict[str, str]] = {
    "^NSEI": {"exchange": "NSE", "tradingsymbol": "Nifty 50", "symboltoken": "99926000"},
    "NIFTY": {"exchange": "NSE", "tradingsymbol": "Nifty 50", "symboltoken": "99926000"},
    "NIFTY 50": {"exchange": "NSE", "tradingsymbol": "Nifty 50", "symboltoken": "99926000"},
    "NIFTY50": {"exchange": "NSE", "tradingsymbol": "Nifty 50", "symboltoken": "99926000"},
    "^NSEBANK": {"exchange": "NSE", "tradingsymbol": "Nifty Bank", "symboltoken": "99926009"},
    "BANKNIFTY": {"exchange": "NSE", "tradingsymbol": "Nifty Bank", "symboltoken": "99926009"},
    "NIFTY BANK": {"exchange": "NSE", "tradingsymbol": "Nifty Bank", "symboltoken": "99926009"},
    "NIFTY_FIN_SERVICE.NS": {"exchange": "NSE", "tradingsymbol": "Nifty Fin Service", "symboltoken": "99926037"},
    "FINNIFTY": {"exchange": "NSE", "tradingsymbol": "Nifty Fin Service", "symboltoken": "99926037"},
    "^NSEMDCP50": {"exchange": "NSE", "tradingsymbol": "NIFTY MID SELECT", "symboltoken": "99926074"},
    "MIDCPNIFTY": {"exchange": "NSE", "tradingsymbol": "NIFTY MID SELECT", "symboltoken": "99926074"},
    "^INDIAVIX": {"exchange": "NSE", "tradingsymbol": "India VIX", "symboltoken": "99926017"},
    "RELIANCE": {"exchange": "NSE", "tradingsymbol": "RELIANCE-EQ", "symboltoken": "2885"},
    "HDFCBANK": {"exchange": "NSE", "tradingsymbol": "HDFCBANK-EQ", "symboltoken": "1333"},
    "ICICIBANK": {"exchange": "NSE", "tradingsymbol": "ICICIBANK-EQ", "symboltoken": "4963"},
    "TCS": {"exchange": "NSE", "tradingsymbol": "TCS-EQ", "symboltoken": "11536"},
    "INFY": {"exchange": "NSE", "tradingsymbol": "INFY-EQ", "symboltoken": "1594"},
    "SBIN": {"exchange": "NSE", "tradingsymbol": "SBIN-EQ", "symboltoken": "3045"},
    "AXISBANK": {"exchange": "NSE", "tradingsymbol": "AXISBANK-EQ", "symboltoken": "5900"},
    "KOTAKBANK": {"exchange": "NSE", "tradingsymbol": "KOTAKBANK-EQ", "symboltoken": "1922"},
    "BHARTIARTL": {"exchange": "NSE", "tradingsymbol": "BHARTIARTL-EQ", "symboltoken": "10604"},
    "LT": {"exchange": "NSE", "tradingsymbol": "LT-EQ", "symboltoken": "11483"},
    "ITC": {"exchange": "NSE", "tradingsymbol": "ITC-EQ", "symboltoken": "1660"},
    "BAJFINANCE": {"exchange": "NSE", "tradingsymbol": "BAJFINANCE-EQ", "symboltoken": "317"},
    "SUNPHARMA": {"exchange": "NSE", "tradingsymbol": "SUNPHARMA-EQ", "symboltoken": "3351"},
    "MARUTI": {"exchange": "NSE", "tradingsymbol": "MARUTI-EQ", "symboltoken": "10999"},
    "TITAN": {"exchange": "NSE", "tradingsymbol": "TITAN-EQ", "symboltoken": "3506"},
    "TATAMOTORS": {"exchange": "NSE", "tradingsymbol": "TATAMOTORS-EQ", "symboltoken": "3456"},
    "TATASTEEL": {"exchange": "NSE", "tradingsymbol": "TATASTEEL-EQ", "symboltoken": "3499"},
    "HAL": {"exchange": "NSE", "tradingsymbol": "HAL-EQ", "symboltoken": "2303"},
    "BEL": {"exchange": "NSE", "tradingsymbol": "BEL-EQ", "symboltoken": "383"},
    "ADANIENT": {"exchange": "NSE", "tradingsymbol": "ADANIENT-EQ", "symboltoken": "25"},
}

_INDEX_LOCK = threading.Lock()
_SCRIP_INDEX: Optional[Dict[str, Any]] = None
_SCRIP_LOADED_AT: float = 0.0


def clean_jwt_token(raw: str) -> str:
    """Strip whitespace/newlines and any repeated 'Bearer ' prefix from an Angel One JWT token."""
    tok = (raw or "").strip()
    tok = re.sub(r"^(?:bearer\s+)+", "", tok, flags=re.IGNORECASE)
    tok = re.sub(r"\s+", "", tok)
    return tok


def _parse_exp_date(exp_str: str) -> _dt.date:
    return _dt.datetime.strptime(exp_str, "%d%b%Y").date()


def _build_scrip_index(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    eq_map: Dict[str, Dict[str, str]] = {}
    opt_map: Dict[str, Dict[str, Any]] = {}
    fno_stocks: List[str] = []
    fno_seen = set()

    for r in rows:
        if not isinstance(r, dict):
            continue
        exch = r.get("exch_seg")
        ts = str(r.get("symbol") or "")
        tok = str(r.get("token") or "")
        if not tok or not ts:
            continue

        if exch == "NSE" and ts.endswith("-EQ"):
            bare = ts[:-3].upper()
            eq_map[bare] = {
                "exchange": "NSE",
                "tradingsymbol": ts,
                "symboltoken": tok,
                "name": str(r.get("name") or bare),
            }
        elif exch == "NFO" and r.get("instrumenttype") in ("OPTIDX", "OPTSTK"):
            name = str(r.get("name") or "").upper()
            exp = str(r.get("expiry") or "").upper()
            if not name or not exp:
                continue
            if r.get("instrumenttype") == "OPTSTK" and name not in fno_seen:
                fno_seen.add(name)
                fno_stocks.append(name)

            opt_type = "CE" if ts.endswith("CE") else ("PE" if ts.endswith("PE") else "")
            if not opt_type:
                continue
            try:
                # Angel One stores option strike multiplied by 100
                strike_raw = float(r.get("strike") or 0) / 100.0
                strike_key = int(round(strike_raw)) if abs(strike_raw - round(strike_raw)) < 0.01 else round(strike_raw, 2)
                lot = int(float(r.get("lotsize") or 1))
            except Exception:
                continue

            u_bucket = opt_map.setdefault(name, {"expiries_set": set(), "by_expiry": {}})
            u_bucket["expiries_set"].add(exp)
            exp_bucket = u_bucket["by_expiry"].setdefault(exp, {})
            st_bucket = exp_bucket.setdefault(strike_key, {"lotsize": lot})
            st_bucket[opt_type] = {"token": tok, "symbol": ts, "lotsize": lot}

    # Sort expiries chronologically for each underlying
    for name, u_bucket in opt_map.items():
        exps = list(u_bucket.pop("expiries_set"))
        def _sort_key(s: str) -> _dt.date:
            try:
                return _parse_exp_date(s)
            except Exception:
                return _dt.date(2099, 12, 31)
        u_bucket["expiries"] = sorted(exps, key=_sort_key)

    fno_stocks.sort()
    return {
        "eq_map": eq_map,
        "opt_map": opt_map,
        "fno_stocks": fno_stocks,
    }


def get_scrip_index(force_refresh: bool = False) -> Dict[str, Any]:
    """Download, cache in backend/data/scrip_master.json, and index Angel One Scrip Master."""
    global _SCRIP_INDEX, _SCRIP_LOADED_AT
    if not force_refresh and _SCRIP_INDEX is not None and (time.time() - _SCRIP_LOADED_AT) < 43200:
        return _SCRIP_INDEX

    with _INDEX_LOCK:
        if not force_refresh and _SCRIP_INDEX is not None and (time.time() - _SCRIP_LOADED_AT) < 43200:
            return _SCRIP_INDEX

        rows: Optional[List[Dict[str, Any]]] = None
        if not force_refresh and os.path.exists(SCRIP_MASTER_PATH):
            try:
                if (time.time() - os.path.getmtime(SCRIP_MASTER_PATH)) < 86400:
                    with open(SCRIP_MASTER_PATH, encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    if isinstance(loaded, list) and len(loaded) > 1000:
                        rows = loaded
            except Exception:
                rows = None

        if rows is None:
            code, fetched = http_json("GET", SCRIP_MASTER_URL, {"Accept": "application/json"}, timeout=25)
            if code == 200 and isinstance(fetched, list) and len(fetched) > 1000:
                rows = fetched
                try:
                    os.makedirs(os.path.dirname(SCRIP_MASTER_PATH), exist_ok=True)
                    tmp = SCRIP_MASTER_PATH + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as fh:
                        json.dump(rows, fh)
                    os.replace(tmp, SCRIP_MASTER_PATH)
                except Exception:
                    pass

        if rows:
            _SCRIP_INDEX = _build_scrip_index(rows)
            _SCRIP_LOADED_AT = time.time()
            return _SCRIP_INDEX

    return _SCRIP_INDEX or {"eq_map": {}, "opt_map": {}, "fno_stocks": []}


def resolve_angel_symbol(symbol: str) -> Dict[str, str]:
    """Map Yahoo/display symbols (^NSEI, BANKNIFTY, RELIANCE.NS) to Angel One SmartAPI symbol + token."""
    raw = (symbol or "^NSEI").strip()
    upper = raw.upper()
    if upper in STATIC_ANGEL_SYMBOLS:
        return dict(STATIC_ANGEL_SYMBOLS[upper])

    bare = bare_nse_symbol(normalize_nse_symbol(raw)).upper()
    if bare in STATIC_ANGEL_SYMBOLS:
        return dict(STATIC_ANGEL_SYMBOLS[bare])

    eq_map = get_scrip_index().get("eq_map") or {}
    if bare in eq_map:
        return dict(eq_map[bare])

    return {"exchange": "NSE", "tradingsymbol": f"{bare}-EQ", "symboltoken": ""}


class AngelOneBrokerAdapter(BrokerAdapter):
    name = "angelone"
    display_name = "Angel One SmartAPI"
    AUTH_URL = "https://apiconnect.angelone.in/rest/auth/angelbroking/user/v1/loginByPassword"
    BASE_URL = "https://apiconnect.angelone.in/rest/secure/angelbroking"

    def __init__(self, api_key: str, client_id: str, access_token: str) -> None:
        self.api_key = (api_key or "").strip()
        self.client_id = (client_id or "").strip().upper()
        self.access_token = clean_jwt_token(access_token or "")

    def _base_headers(self) -> Dict[str, str]:
        return {
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": "127.0.0.1",
            "X-ClientPublicIP": "127.0.0.1",
            "X-MACAddress": "00:00:00:00:00:00",
            "X-PrivateKey": self.api_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _headers(self) -> Dict[str, str]:
        h = self._base_headers()
        if self.access_token:
            h["Authorization"] = f"Bearer {self.access_token}"
        return h

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.access_token)

    @classmethod
    def login_with_mpin(cls, client_id: str, api_key: str, mpin: str, totp: str) -> Dict[str, Any]:
        """Direct SmartAPI Auto-Login via Client ID + API Key + MPIN + 6-digit TOTP."""
        cid = (client_id or "").strip().upper()
        key = (api_key or "").strip()
        pin = (mpin or "").strip()
        otp = re.sub(r"\s+", "", (totp or "").strip())

        if not cid or not key:
            return {"ok": False, "message": "Client ID and Angel One API Key are required for Auto-Login."}
        if not pin:
            return {"ok": False, "message": "Angel One 4-digit MPIN is required for Auto-Login."}
        if not re.fullmatch(r"\d{6}", otp):
            return {"ok": False, "message": "TOTP must be a valid 6-digit authenticator code."}

        adapter = cls(api_key=key, client_id=cid, access_token="")
        payload = {"clientcode": cid, "password": pin, "totp": otp}
        code, body = http_json("POST", cls.AUTH_URL, adapter._base_headers(), payload=payload, timeout=12)

        if code == 200 and isinstance(body, dict) and body.get("status") and isinstance(body.get("data"), dict):
            data = body["data"]
            jwt_tok = clean_jwt_token(str(data.get("jwtToken") or ""))
            ref_tok = str(data.get("refreshToken") or "").strip()
            feed_tok = str(data.get("feedToken") or "").strip()
            if not jwt_tok:
                return {"ok": False, "http_status": code, "message": "Angel One login succeeded but returned empty jwtToken."}
            return {
                "ok": True,
                "http_status": code,
                "jwt_token": jwt_tok,
                "refresh_token": ref_tok,
                "feed_token": feed_tok,
                "message": f"Auto-Login succeeded for {cid}; fresh SmartAPI JWT cached.",
            }

        err_code = body.get("errorcode") if isinstance(body, dict) else ""
        err_msg = (body.get("message") or body.get("error") or str(body)) if isinstance(body, dict) else str(body)
        hint = ""
        if "totp" in str(err_msg).lower():
            hint = " Generate a fresh 6-digit TOTP from your authenticator app and retry immediately."
        elif "password" in str(err_msg).lower() or "mpin" in str(err_msg).lower():
            hint = " Verify your 4-digit Angel One MPIN and Client ID."
        elif "api" in str(err_msg).lower() or code == 401:
            hint = " Check your SmartAPI X-PrivateKey (API Key)."
        return {
            "ok": False,
            "http_status": code,
            "errorcode": err_code,
            "message": f"Angel One Auto-Login failed (HTTP {code} {err_code}): {err_msg}.{hint}".strip(),
        }

    def test_connection(self) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "broker": self.name,
                "display_name": self.display_name,
                "connected": False,
                "message": "Enter Angel One API Key + JWT Access Token (or use MPIN + 6-digit TOTP Auto-Login).",
            }

        prof_url = f"{self.BASE_URL}/user/v1/getProfile"
        if self.client_id:
            prof_url += f"?clientcode={self.client_id}"
        p_code, p_body = http_json("GET", prof_url, self._headers(), timeout=10)
        r_code, r_body = http_json("GET", f"{self.BASE_URL}/user/v1/getRMS", self._headers(), timeout=10)

        prof_ok = p_code == 200 and isinstance(p_body, dict) and bool(p_body.get("status"))
        rms_ok = r_code == 200 and isinstance(r_body, dict) and bool(r_body.get("status"))

        if prof_ok or rms_ok:
            pdata = (p_body.get("data") or {}) if isinstance(p_body, dict) else {}
            user_name = pdata.get("name") or self.client_id or "SmartAPI User"
            rdata = (r_body.get("data") or {}) if isinstance(r_body, dict) else {}
            avail = float(rdata.get("availablecash") or rdata.get("net") or 0.0)
            return {
                "broker": self.name,
                "display_name": self.display_name,
                "connected": True,
                "http_status": r_code if rms_ok else p_code,
                "profile_name": user_name,
                "client_id": pdata.get("clientcode") or self.client_id,
                "message": f"Connected to Angel One SmartAPI ({user_name}) | Margin: {format_inr(avail)}",
            }

        err_body = r_body if isinstance(r_body, dict) and r_body.get("message") else (p_body if isinstance(p_body, dict) else {})
        err_code = err_body.get("errorcode") or ""
        err_msg = err_body.get("message") or err_body.get("error") or err_body.get("raw") or "Invalid JWT or API Key"
        hint = ""
        if "AG8001" in str(err_code) or "AG8002" in str(err_code) or "invalid token" in str(err_msg).lower():
            hint = " Token is expired/invalid — use MPIN + TOTP Auto-Login or paste a fresh JWT without extra spaces."
        elif "AB10" in str(err_code) or "api key" in str(err_msg).lower():
            hint = " Verify your SmartAPI API Key matches the Client ID."
        return {
            "broker": self.name,
            "display_name": self.display_name,
            "connected": False,
            "http_status": r_code or p_code,
            "errorcode": err_code,
            "message": f"Angel One auth failed (HTTP {r_code or p_code} {err_code}): {err_msg}.{hint}".strip(),
        }

    def get_margin(self) -> Dict[str, Any]:
        if not self.is_configured:
            return {"broker": self.name, "available_margin": 0.0, "available_margin_inr": "₹0.00", "error": "Not configured"}
        code, body = http_json("GET", f"{self.BASE_URL}/user/v1/getRMS", self._headers(), timeout=10)
        if code != 200 or not isinstance(body, dict) or not body.get("status"):
            err = body.get("message") if isinstance(body, dict) else f"HTTP {code}"
            return {"broker": self.name, "available_margin": 0.0, "available_margin_inr": "₹0.00", "error": str(err)}
        data = body.get("data") or {}
        avail = float(data.get("availablecash") or data.get("net") or 0.0)
        util = float(data.get("utiliseddebits") or 0.0)
        return {
            "broker": self.name,
            "available_margin": round(avail, 2),
            "available_margin_inr": format_inr(avail),
            "utilized_margin": round(util, 2),
            "utilized_margin_inr": format_inr(util),
            "currency": "INR",
        }

    def get_positions(self) -> List[Dict[str, Any]]:
        if not self.is_configured:
            return []
        code, body = http_json("GET", f"{self.BASE_URL}/order/v1/getPosition", self._headers(), timeout=10)
        if code == 200 and isinstance(body, dict) and body.get("status"):
            return body.get("data") or []
        return []

    def get_holdings(self) -> Dict[str, Any]:
        if not self.is_configured:
            return {"holdings": [], "totalholding": None}
        code, body = http_json("GET", f"{self.BASE_URL}/portfolio/v1/getAllHolding", self._headers(), timeout=10)
        if code == 200 and isinstance(body, dict) and body.get("status"):
            data = body.get("data") or {}
            return {
                "holdings": data.get("holdings") or [],
                "totalholding": data.get("totalholding"),
            }
        return {"holdings": [], "totalholding": None}

    def get_batch_quotes(self, exchange_tokens: Dict[str, List[str]], mode: str = "FULL") -> Dict[str, Dict[str, Any]]:
        """Batch-fetch FULL exchange quotes from Angel One SmartAPI (<=45 tokens per call)."""
        out: Dict[str, Dict[str, Any]] = {}
        if not self.is_configured:
            return out

        quote_url = f"{self.BASE_URL}/market/v1/quote/"
        for exch, tokens in exchange_tokens.items():
            clean_toks = [str(t).strip() for t in tokens if str(t).strip()]
            for i in range(0, len(clean_toks), 45):
                chunk = clean_toks[i : i + 45]
                code, body = http_json(
                    "POST",
                    quote_url,
                    self._headers(),
                    payload={"mode": mode, "exchangeTokens": {exch: chunk}},
                    timeout=12,
                )
                if code == 200 and isinstance(body, dict) and body.get("status"):
                    fetched = ((body.get("data") or {}).get("fetched") or [])
                    for item in fetched:
                        tok = str(item.get("symbolToken") or "")
                        if tok:
                            out[tok] = item
                # Polite pause to respect SmartAPI per-second rate limit across multi-batch chains
                if i + 45 < len(clean_toks):
                    time.sleep(0.15)
        return out

    def get_ltp(self, symbol: str) -> Dict[str, Any]:
        mapped = resolve_angel_symbol(symbol)
        broker_diag: Optional[str] = None
        if self.is_configured and mapped.get("symboltoken"):
            quotes = self.get_batch_quotes({mapped["exchange"]: [mapped["symboltoken"]]}, mode="FULL")
            item = quotes.get(mapped["symboltoken"])
            if item and float(item.get("ltp") or 0.0) > 0:
                ltp_val = float(item["ltp"])
                return {
                    "broker": self.name,
                    "symbol": normalize_nse_symbol(symbol),
                    "display_symbol": mapped["tradingsymbol"],
                    "angel_exchange": mapped["exchange"],
                    "angel_symboltoken": mapped["symboltoken"],
                    "ltp": round(ltp_val, 2),
                    "ltp_inr": format_inr(ltp_val),
                    "change_pct": float(item.get("percentChange") or 0.0),
                    "source": "Angel One SmartAPI Live LTP",
                }
            # Fallback to getLtpData single endpoint
            payload = {
                "exchange": mapped["exchange"],
                "tradingsymbol": mapped["tradingsymbol"],
                "symboltoken": mapped["symboltoken"],
            }
            code, body = http_json("POST", f"{self.BASE_URL}/order/v1/getLtpData", self._headers(), payload=payload, timeout=10)
            if code == 200 and isinstance(body, dict) and body.get("status") and isinstance(body.get("data"), dict):
                ltp_val = float(body["data"].get("ltp") or 0.0)
                if ltp_val > 0:
                    return {
                        "broker": self.name,
                        "symbol": normalize_nse_symbol(symbol),
                        "display_symbol": mapped["tradingsymbol"],
                        "angel_exchange": mapped["exchange"],
                        "angel_symboltoken": mapped["symboltoken"],
                        "ltp": round(ltp_val, 2),
                        "ltp_inr": format_inr(ltp_val),
                        "source": "Angel One SmartAPI Live LTP",
                    }
            err_msg = body.get("message") if isinstance(body, dict) else f"HTTP {code}"
            broker_diag = f"SmartAPI quote ({mapped['tradingsymbol']} #{mapped['symboltoken']}): {err_msg}"

        q = live_quote_yf(symbol)
        return {
            "broker": self.name,
            "symbol": q["symbol"],
            "display_symbol": q["display_symbol"],
            "angel_tradingsymbol": mapped["tradingsymbol"],
            "angel_symboltoken": mapped.get("symboltoken") or "",
            "ltp": q["price"],
            "ltp_inr": format_inr(q["price"]),
            "source": f"NSE Live Feed (Mapped: {mapped['tradingsymbol']} #{mapped.get('symboltoken') or 'N/A'})",
            "broker_diagnostic": broker_diag,
        }

    def place_order(self, order: Dict[str, Any]) -> Dict[str, Any]:
        mapped = resolve_angel_symbol(order.get("symbol", "^NSEI"))
        payload = {
            "variety": "NORMAL",
            "tradingsymbol": order.get("instrument") or mapped["tradingsymbol"],
            "symboltoken": order.get("symboltoken") or mapped.get("symboltoken") or "",
            "transactiontype": str(order.get("side", "BUY")).upper(),
            "exchange": "NFO" if "CE" in str(order.get("instrument", "")) or "PE" in str(order.get("instrument", "")) else "NSE",
            "ordertype": "LIMIT" if order.get("limit_price") else "MARKET",
            "producttype": "INTRADAY",
            "duration": "DAY",
            "price": str(order.get("limit_price") or 0),
            "quantity": str(int(order.get("qty") or 1)),
        }
        code, body = http_json("POST", f"{self.BASE_URL}/order/v1/placeOrder", self._headers(), payload=payload, timeout=10)
        if code == 200 and isinstance(body, dict) and body.get("status"):
            return {"ok": True, "broker": self.name, "order_id": (body.get("data") or {}).get("orderid"), "raw": body}
        raise RuntimeError(f"Angel One order error (HTTP {code}): {body}")
