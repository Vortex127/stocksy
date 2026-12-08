"""SQLite portfolio tracking."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DB_PATH = BASE / "psx.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS holdings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    qty REAL NOT NULL,
    buy_price REAL NOT NULL,
    buy_date TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT PRIMARY KEY,
    added_at TEXT NOT NULL
);
"""


def _conn():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = _conn()
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def list_holdings() -> list[dict]:
    conn = _conn()
    rows = conn.execute("SELECT * FROM holdings ORDER BY symbol").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_holding(symbol, qty, buy_price, buy_date=None, notes=None) -> dict:
    conn = _conn()
    cur = conn.execute(
        "INSERT INTO holdings(symbol,qty,buy_price,buy_date,notes,created_at) VALUES (?,?,?,?,?,?)",
        (symbol.upper().strip(), float(qty), float(buy_price), buy_date, notes, datetime.now().isoformat()),
    )
    conn.commit()
    rid = cur.lastrowid
    conn.close()
    return {"id": rid, "symbol": symbol.upper().strip(), "qty": qty, "buy_price": buy_price}


def update_holding(hid, qty=None, buy_price=None, buy_date=None, notes=None):
    conn = _conn()
    row = conn.execute("SELECT * FROM holdings WHERE id=?", (hid,)).fetchone()
    if not row:
        conn.close()
        return None
    qty = row["qty"] if qty is None else float(qty)
    buy_price = row["buy_price"] if buy_price is None else float(buy_price)
    buy_date = row["buy_date"] if buy_date is None else buy_date
    notes = row["notes"] if notes is None else notes
    conn.execute("UPDATE holdings SET qty=?,buy_price=?,buy_date=?,notes=? WHERE id=?",
                 (qty, buy_price, buy_date, notes, hid))
    conn.commit()
    conn.close()
    return {"id": hid}


def delete_holding(hid):
    conn = _conn()
    conn.execute("DELETE FROM holdings WHERE id=?", (hid,))
    conn.commit()
    conn.close()
    return {"deleted": hid}


def add_watch(symbol):
    conn = _conn()
    try:
        conn.execute("INSERT OR IGNORE INTO watchlist(symbol,added_at) VALUES (?,?)",
                     (symbol.upper().strip(), datetime.now().isoformat()))
        conn.commit()
    finally:
        conn.close()


def remove_watch(symbol):
    conn = _conn()
    conn.execute("DELETE FROM watchlist WHERE symbol=?", (symbol.upper().strip(),))
    conn.commit()
    conn.close()


def list_watch() -> list[str]:
    conn = _conn()
    rows = conn.execute("SELECT symbol FROM watchlist ORDER BY symbol").fetchall()
    conn.close()
    return [r["symbol"] for r in rows]
