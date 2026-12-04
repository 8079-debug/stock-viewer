"""SQLite 存取：一张 symbols 元数据表 + 一张 bars 行情表。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "stock.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS symbols (
    code       TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    market     TEXT NOT NULL,
    source     TEXT,
    adjust     TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS bars (
    code   TEXT NOT NULL,
    date   TEXT NOT NULL,
    open   REAL, high REAL, low REAL, close REAL,
    volume REAL, amount REAL,
    PRIMARY KEY (code, date)
);
CREATE INDEX IF NOT EXISTS idx_bars_code_date ON bars(code, date);
CREATE TABLE IF NOT EXISTS universe (
    market TEXT NOT NULL,
    code   TEXT NOT NULL,
    name   TEXT NOT NULL,
    PRIMARY KEY (market, code)
);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def save_bars(code: str, name: str, market: str, df: pd.DataFrame,
              source: str, adjust: str) -> int:
    """整体覆盖某标的的行情（历史数据一次拉全量，重复写即为刷新）。"""
    init_db()
    rows = [
        (code, str(r.date)[:10], float(r.open), float(r.high), float(r.low),
         float(r.close), float(r.volume or 0), float(getattr(r, "amount", 0) or 0))
        for r in df.itertuples(index=False)
    ]
    with connect() as conn:
        conn.execute("DELETE FROM bars WHERE code = ?", (code,))
        conn.executemany(
            "INSERT INTO bars(code,date,open,high,low,close,volume,amount) "
            "VALUES (?,?,?,?,?,?,?,?)", rows)
        conn.execute(
            "INSERT INTO symbols(code,name,market,source,adjust,updated_at) "
            "VALUES (?,?,?,?,?,datetime('now','localtime')) "
            "ON CONFLICT(code) DO UPDATE SET name=excluded.name, market=excluded.market, "
            "source=excluded.source, adjust=excluded.adjust, updated_at=excluded.updated_at",
            (code, name, market, source, adjust))
    return len(rows)


def load_bars(code: str) -> pd.DataFrame:
    init_db()
    with connect() as conn:
        df = pd.read_sql_query(
            "SELECT date,open,high,low,close,volume,amount FROM bars "
            "WHERE code = ? ORDER BY date", conn, params=(code,))
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    return df


def list_symbols() -> pd.DataFrame:
    init_db()
    with connect() as conn:
        return pd.read_sql_query(
            "SELECT s.code, s.name, s.market, s.source, s.adjust, s.updated_at, "
            "       MIN(b.date) AS first_date, MAX(b.date) AS last_date, COUNT(b.date) AS bars "
            "FROM symbols s LEFT JOIN bars b ON b.code = s.code "
            "GROUP BY s.code ORDER BY s.market, s.code", conn)


def delete_symbol(code: str) -> None:
    """把标的连同它的行情一起删掉。"""
    init_db()
    with connect() as conn:
        conn.execute("DELETE FROM bars WHERE code = ?", (code,))
        conn.execute("DELETE FROM symbols WHERE code = ?", (code,))


def save_universe(market: str, df: pd.DataFrame) -> int:
    """整体覆盖某市场的全市场清单（只存代码和名称，不拉行情）。"""
    init_db()
    rows = [(market, str(r.code), str(r.name)) for r in df.itertuples(index=False)]
    with connect() as conn:
        conn.execute("DELETE FROM universe WHERE market = ?", (market,))
        conn.executemany(
            "INSERT OR REPLACE INTO universe(market,code,name) VALUES (?,?,?)", rows)
    return len(rows)


def load_universe(market: str, keyword: str = "", limit: int = 300) -> pd.DataFrame:
    """按市场取清单，keyword 同时匹配代码和名称。"""
    init_db()
    sql = "SELECT code, name FROM universe WHERE market = ?"
    params: list = [market]
    if keyword.strip():
        sql += " AND (code LIKE ? OR name LIKE ?)"
        kw = f"%{keyword.strip()}%"
        params += [kw, kw]
    sql += " ORDER BY code LIMIT ?"
    params.append(int(limit))
    with connect() as conn:
        return pd.read_sql_query(sql, conn, params=params)


def count_universe() -> dict[str, int]:
    init_db()
    with connect() as conn:
        return dict(conn.execute(
            "SELECT market, COUNT(*) FROM universe GROUP BY market").fetchall())
