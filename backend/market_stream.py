"""Real-Time Angel One SmartWebSocketV2 & REST mode='FULL' Tick Stream Engine."""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional

from brokers import manager as broker_manager
from brokers.angelone import AngelOneBrokerAdapter, STATIC_ANGEL_SYMBOLS
from skills.india_market import ist_now


CORE_WATCHLIST_KEYS = ["^NSEI", "^NSEBANK", "NIFTY_FIN_SERVICE.NS", "RELIANCE", "HDFCBANK", "TCS", "ICICIBANK", "SBIN", "INFY"]


class MarketStreamManager:
    _instance: Optional["MarketStreamManager"] = None

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ticks: Dict[str, Dict[str, Any]] = {}
        self._running: bool = False
        self._ws_connected: bool = False
        self._mode: str = "IDLE"
        self._last_update_ist: Optional[str] = None
        self._thread: Optional[threading.Thread] = None
        self._ws_obj: Any = None
        self._error: Optional[str] = None

    @classmethod
    def instance(cls) -> "MarketStreamManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _update_tick(self, token: str, payload: Dict[str, Any]) -> None:
        with self._lock:
            cur = dict(self._ticks.get(token) or {})
            cur.update(payload)
            cur["updated_ts"] = time.time()
            self._ticks[token] = cur
            self._last_update_ist = ist_now().strftime("%Y-%m-%d %H:%M:%S IST")

    def get_tick(self, token: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._ticks.get(str(token))
            if row and (time.time() - float(row.get("updated_ts") or 0)) < 120.0:
                return dict(row)
        return None

    def _refresh_rest_full(self) -> None:
        angel = broker_manager.get_adapter("angelone")
        if not isinstance(angel, AngelOneBrokerAdapter) or not angel.is_configured:
            self._mode = "REST_UNCONFIGURED"
            return
        toks = [STATIC_ANGEL_SYMBOLS[k]["symboltoken"] for k in CORE_WATCHLIST_KEYS if k in STATIC_ANGEL_SYMBOLS]
        quotes = angel.get_batch_quotes({"NSE": toks}, mode="FULL")
        for tok, q in quotes.items():
            self._update_tick(tok, q)
        if not self._ws_connected:
            self._mode = "REST_FULL_POLLING"

    def _start_smart_ws_if_ready(self) -> None:
        env = broker_manager._read_env()
        api_key = env.get("ANGEL_API_KEY", "").strip()
        client_id = env.get("ANGEL_CLIENT_ID", "").strip()
        jwt_tok = env.get("ANGEL_ACCESS_TOKEN", "").strip()
        feed_tok = env.get("ANGEL_FEED_TOKEN", "").strip()
        if not (api_key and client_id and jwt_tok and feed_tok):
            return
        try:
            from SmartApi.smartWebSocketV2 import SmartWebSocketV2
        except Exception:
            return

        toks = [STATIC_ANGEL_SYMBOLS[k]["symboltoken"] for k in CORE_WATCHLIST_KEYS if k in STATIC_ANGEL_SYMBOLS]

        def _on_data(wsapp, message):
            try:
                if isinstance(message, dict) and message.get("token"):
                    tok = str(message["token"])
                    ltp = float(message.get("last_traded_price", 0)) / 100.0
                    self._update_tick(tok, {
                        "ltp": ltp,
                        "tradeVolume": int(message.get("volume_trade_for_the_day") or 0),
                        "opnInterest": int(message.get("open_interest") or 0),
                        "totBuyQuan": int(message.get("total_buy_quantity") or 0),
                        "totSellQuan": int(message.get("total_sell_quantity") or 0),
                    })
                    self._ws_connected = True
                    self._mode = "SmartWebSocketV2 + REST FULL"
            except Exception:
                pass

        def _on_open(wsapp):
            try:
                self._ws_connected = True
                self._mode = "SmartWebSocketV2 LIVE"
                wsapp.subscribe("paavan_core", 3, [{"exchangeType": 1, "tokens": toks}])
            except Exception as exc:
                self._error = str(exc)

        def _on_error(wsapp, error):
            self._ws_connected = False
            self._error = str(error)

        def _on_close(wsapp):
            self._ws_connected = False

        try:
            sws = SmartWebSocketV2(jwt_tok, api_key, client_id, feed_tok)
            sws.on_open = _on_open
            sws.on_data = _on_data
            sws.on_error = _on_error
            sws.on_close = _on_close
            self._ws_obj = sws
            t_ws = threading.Thread(target=sws.connect, daemon=True)
            t_ws.start()
        except Exception as exc:
            self._error = str(exc)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._start_smart_ws_if_ready()

        def _loop() -> None:
            while self._running:
                try:
                    self._refresh_rest_full()
                except Exception as exc:
                    self._error = str(exc)
                time.sleep(20.0)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        try:
            if self._ws_obj is not None:
                self._ws_obj.close_connection()
        except Exception:
            pass

    def status(self) -> Dict[str, Any]:
        with self._lock:
            cnt = len(self._ticks)
        return {
            "running": self._running,
            "ws_connected": self._ws_connected,
            "mode": self._mode,
            "tracked_tokens": cnt,
            "last_update_ist": self._last_update_ist,
            "error": self._error,
        }
