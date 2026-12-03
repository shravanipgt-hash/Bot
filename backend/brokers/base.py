"""Abstract Broker Adapter interface & shared HTTP helper for PAAVAN ALGO."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

import requests


def http_json(
    method: str,
    url: str,
    headers: Dict[str, str],
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 10,
) -> tuple[int, Any]:
    """Perform an HTTP JSON request and return (status_code, parsed_json_or_error)."""
    try:
        resp = requests.request(method, url, headers=headers, json=payload, timeout=timeout)
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text[:350]}
        return resp.status_code, body
    except Exception as exc:
        return 0, {"error": str(exc)}


class BrokerAdapter(ABC):
    name: str = "base"
    display_name: str = "Base Broker"

    @abstractmethod
    def test_connection(self) -> Dict[str, Any]:
        """Verify credentials and return connection status + diagnostics."""

    @abstractmethod
    def get_margin(self) -> Dict[str, Any]:
        """Return available INR cash/margin telemetry."""

    @abstractmethod
    def get_positions(self) -> List[Dict[str, Any]]:
        """Return open positions."""

    @abstractmethod
    def get_ltp(self, symbol: str) -> Dict[str, Any]:
        """Return live LTP quote in INR."""

    @abstractmethod
    def place_order(self, order: Dict[str, Any]) -> Dict[str, Any]:
        """Route an order (only invoked when safety gates pass)."""
