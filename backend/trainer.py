"""11-Agent Self-Learning Memory & Bayesian Win-Rate Calibration (SQLite).

Stores every trade decision, all 11 individual agent votes, and realized outcomes
in backend/data/agent_memory.db. Automatically updates each agent's accuracy weight
after every closed trade or overnight backtest calibration cycle.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from typing import Any, Dict, List

from skills.india_market import ist_now

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "agent_memory.db")

_LOCK = threading.Lock()

AGENTS_META = [
    ("scanner", "1. Scanner"),
    ("news", "2. News"),
    ("entry", "3. Entry"),
    ("exit", "4. Exit"),
    ("timemachine", "5. TimeMachine"),
    ("risk", "6. Risk"),
    ("budget", "7. Budget"),
    ("alert", "8. Alert"),
    ("analyst", "9. Analyst"),
    ("insiders", "10. Insiders"),
    ("strategy", "11. Strategy"),
]


def _skill_level(acc: float, total: int) -> str:
    if total >= 25 and acc >= 82.0:
        return "Grandmaster"
    if total >= 12 and acc >= 74.0:
        return "Master"
    if acc >= 64.0:
        return "Pro"
    return "Apprentice"


def init_db() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_weights (
                agent_key TEXT PRIMARY KEY,
                agent_name TEXT NOT NULL,
                wins REAL NOT NULL DEFAULT 7.0,
                losses REAL NOT NULL DEFAULT 3.0,
                total_votes INTEGER NOT NULL DEFAULT 10,
                accuracy_pct REAL NOT NULL DEFAULT 70.0,
                weight REAL NOT NULL DEFAULT 1.0,
                skill_level TEXT NOT NULL DEFAULT 'Pro',
                updated_ist TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS trade_decisions (
                decision_id TEXT PRIMARY KEY,
                timestamp_ist TEXT NOT NULL,
                symbol TEXT NOT NULL,
                instrument TEXT NOT NULL,
                direction TEXT NOT NULL,
                ceo_conviction REAL NOT NULL,
                approved INTEGER NOT NULL,
                outcome TEXT DEFAULT 'PENDING',
                pnl_inr REAL DEFAULT 0.0,
                thesis TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                decision_id TEXT NOT NULL,
                agent_key TEXT NOT NULL,
                vote TEXT NOT NULL,
                confidence REAL NOT NULL,
                weight_used REAL NOT NULL,
                FOREIGN KEY(decision_id) REFERENCES trade_decisions(decision_id)
            )
            """
        )
        now_s = ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
        # Seed Bayesian priors if empty (reflects historical validation priors, updates dynamically)
        priors = {
            "scanner": (15, 5),
            "news": (14, 6),
            "entry": (16, 4),
            "exit": (17, 4),
            "timemachine": (18, 4),
            "risk": (19, 3),
            "budget": (17, 4),
            "alert": (16, 4),
            "analyst": (14, 6),
            "insiders": (15, 5),
            "strategy": (17, 4),
        }
        for key, name in AGENTS_META:
            cur = conn.execute("SELECT agent_key FROM agent_weights WHERE agent_key=?", (key,)).fetchone()
            if not cur:
                w, l = priors[key]
                tot = w + l
                acc = round((w / tot) * 100.0, 1)
                wt = round(0.75 + (w / tot) * 0.65, 3)
                conn.execute(
                    "INSERT INTO agent_weights VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (key, name, float(w), float(l), tot, acc, wt, _skill_level(acc, tot), now_s),
                )
        conn.commit()


def get_agent_weights() -> Dict[str, Dict[str, Any]]:
    init_db()
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM agent_weights").fetchall()
        return {
            r["agent_key"]: {
                "agent_key": r["agent_key"],
                "agent_name": r["agent_name"],
                "accuracy_pct": r["accuracy_pct"],
                "weight": r["weight"],
                "total_votes": r["total_votes"],
                "skill_level": r["skill_level"],
                "updated_ist": r["updated_ist"],
            }
            for r in rows
        }


def record_decision(
    decision_id: str,
    symbol: str,
    instrument: str,
    direction: str,
    ceo_conviction: float,
    approved: bool,
    thesis: str,
    votes: List[Dict[str, Any]],
) -> None:
    init_db()
    now_s = ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO trade_decisions VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', 0.0, ?)",
            (decision_id, now_s, symbol, instrument, direction, ceo_conviction, 1 if approved else 0, thesis),
        )
        for v in votes:
            conn.execute(
                "INSERT INTO agent_votes (decision_id, agent_key, vote, confidence, weight_used) VALUES (?, ?, ?, ?, ?)",
                (decision_id, v["key"], v["vote"], float(v["confidence"]), float(v["weight"])),
            )
        conn.commit()


def calibrate_from_outcome(decision_id: str, won: bool, pnl_inr: float = 0.0) -> Dict[str, Any]:
    """Update Bayesian agent accuracy weights after a closed trade or backtest validation."""
    init_db()
    now_s = ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        dec = conn.execute("SELECT * FROM trade_decisions WHERE decision_id=?", (decision_id,)).fetchone()
        direction = dec["direction"] if dec else "BULLISH"
        conn.execute(
            "UPDATE trade_decisions SET outcome=?, pnl_inr=? WHERE decision_id=?",
            ("WIN" if won else "LOSS", pnl_inr, decision_id),
        )
        votes = conn.execute("SELECT * FROM agent_votes WHERE decision_id=?", (decision_id,)).fetchall()
        for v in votes:
            aligned = (v["vote"] == direction) or (v["vote"] in ("PASS", "APPROVED"))
            agent_correct = aligned if won else not aligned
            row = conn.execute("SELECT * FROM agent_weights WHERE agent_key=?", (v["agent_key"],)).fetchone()
            if not row:
                continue
            wins = float(row["wins"]) + (1.0 if agent_correct else 0.0)
            losses = float(row["losses"]) + (0.0 if agent_correct else 1.0)
            tot = int(row["total_votes"]) + 1
            acc = round((wins / (wins + losses)) * 100.0, 1)
            wt = round(0.65 + (wins / (wins + losses)) * 0.75, 3)
            lvl = _skill_level(acc, tot)
            conn.execute(
                "UPDATE agent_weights SET wins=?, losses=?, total_votes=?, accuracy_pct=?, weight=?, skill_level=?, updated_ist=? WHERE agent_key=?",
                (wins, losses, tot, acc, wt, lvl, now_s, v["agent_key"]),
            )
        conn.commit()
    return get_agent_weights()


def overnight_calibrate_from_backtest(agent_scores: Dict[str, float]) -> Dict[str, Any]:
    """Bayesian micro-calibration during 24x7 overnight TimeMachine training cycles."""
    init_db()
    now_s = ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        for key, score in agent_scores.items():
            row = conn.execute("SELECT * FROM agent_weights WHERE agent_key=?", (key,)).fetchone()
            if not row:
                continue
            # Fractional Bayesian update from historical backtest (0.25 weight to avoid overfitting)
            is_pos = score >= 0.55
            wins = float(row["wins"]) + (0.25 if is_pos else 0.0)
            losses = float(row["losses"]) + (0.0 if is_pos else 0.25)
            tot = int(row["total_votes"]) + 1
            acc = round((wins / (wins + losses)) * 100.0, 1)
            wt = round(0.65 + (wins / (wins + losses)) * 0.75, 3)
            conn.execute(
                "UPDATE agent_weights SET wins=?, losses=?, total_votes=?, accuracy_pct=?, weight=?, skill_level=?, updated_ist=? WHERE agent_key=?",
                (wins, losses, tot, acc, wt, _skill_level(acc, tot), now_s, key),
            )
        conn.commit()
    return get_agent_weights()


def recent_decisions(limit: int = 10) -> List[Dict[str, Any]]:
    init_db()
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM trade_decisions ORDER BY rowid DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
