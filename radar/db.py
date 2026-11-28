"""SQLite storage for insider trades and the filings already processed."""

import sqlite3
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS filings (
    accession TEXT PRIMARY KEY,
    filed     TEXT NOT NULL,
    n_trades  INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS trades (
    accession   TEXT NOT NULL,
    tx_index    INTEGER NOT NULL,
    owner_cik   TEXT NOT NULL,
    filed       TEXT,
    issuer_cik  TEXT,
    ticker      TEXT,
    issuer_name TEXT,
    owner_name  TEXT,
    role        TEXT,
    trade_date  TEXT,
    code        TEXT,
    shares      REAL,
    price       REAL,
    value       REAL,
    owned_after REAL,
    direct      INTEGER,
    joint       INTEGER,
    PRIMARY KEY (accession, tx_index, owner_cik)
);
CREATE INDEX IF NOT EXISTS trades_issuer_date ON trades (issuer_cik, trade_date);
CREATE INDEX IF NOT EXISTS trades_code_date ON trades (code, trade_date);
"""

COLS = ["accession", "tx_index", "owner_cik", "filed", "issuer_cik", "ticker", "issuer_name", "owner_name",
        "role", "trade_date", "code", "shares", "price", "value", "owned_after", "direct", "joint"]


def connect(path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    return con


def seen(con, accession: str) -> bool:
    return con.execute("SELECT 1 FROM filings WHERE accession = ?", (accession,)).fetchone() is not None


def save_filing(con, accession: str, filed: str, rows: list[dict]) -> None:
    con.execute("INSERT OR REPLACE INTO filings VALUES (?, ?, ?)", (accession, filed, len(rows)))
    con.executemany(
        f"INSERT OR REPLACE INTO trades ({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})",
        [tuple(int(r[c]) if c in ("direct", "joint") else r.get(c) for c in COLS) for r in rows])


def trades(con, since: str = "0000", code: str = None) -> pd.DataFrame:
    q, args = "SELECT * FROM trades WHERE trade_date >= ?", [since]
    if code:
        q += " AND code = ?"
        args.append(code)
    return pd.read_sql_query(q + " ORDER BY trade_date", con, params=args)


def stats(con) -> dict:
    f = con.execute("SELECT COUNT(*), MIN(filed), MAX(filed) FROM filings").fetchone()
    t = con.execute("SELECT COUNT(*), SUM(code = 'P') FROM trades").fetchone()
    return {"filings": f[0], "first_filed": f[1], "last_filed": f[2], "trades": t[0], "purchases": t[1] or 0}
