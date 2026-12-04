"""行情回看器的 MCP 服务：让 AI 直接查本地行情库、触发数据更新。

由 MCP 客户端以 stdio 方式启动：
    e:\\stock\\.venv\\Scripts\\python.exe e:\\stock\\mcp_server.py
"""
from __future__ import annotations

import math

import pandas as pd
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from core import db, metrics, sources, updater

server = MCPServer(
    "stock-quotes",
    instructions=("本地行情库查询，覆盖 A股 / 港股 / 美股。数据是日线、不复权"
                  "（分红日会有跳空），长期涨跌幅会低于真实持有收益。"
                  "成交额单位随市场不同：A股人民币、港股港元、美股美元。"
                  "所有日期参数用 YYYY-MM-DD。"),
)


def _load(code: str) -> pd.DataFrame:
    if code not in sources.SYMBOLS:
        raise ToolError(f"未知标的 {code}，可选：{', '.join(sources.SYMBOLS)}")
    df = metrics.add_indicators(db.load_bars(code))
    if df.empty:
        raise ToolError(f"{code} 在本地库里没有行情，先调用 update_data")
    return df


def _slice(df: pd.DataFrame, start: str | None, end: str | None) -> pd.DataFrame:
    if start:
        df = df[df["date"] >= pd.Timestamp(start)]
    if end:
        df = df[df["date"] <= pd.Timestamp(end)]
    return df


def _num(v) -> float | None:
    if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v):
        return None
    return float(v)


@server.tool()
def list_symbols() -> list[dict]:
    """列出本地库里所有标的：代码、名称、市场、数据源、复权状态、首末日期、K 线根数。"""
    out = []
    for r in db.list_symbols().itertuples(index=False):
        out.append({
            "code": r.code, "name": r.name, "market": r.market,
            "source": r.source, "adjust": r.adjust, "updated_at": r.updated_at,
            "first_date": r.first_date, "last_date": r.last_date,
            "bars": int(r.bars) if pd.notna(r.bars) else 0,
        })
    return out


@server.tool()
def get_bars(code: str, start: str | None = None, end: str | None = None,
             limit: int = 200) -> dict:
    """查某标的的日线。start/end 为 YYYY-MM-DD，缺省表示不限制；limit 取最近多少根（默认 200）。"""
    df = _slice(_load(code), start, end).tail(max(1, min(int(limit), 5000)))
    bars = [{
        "date": r.date.strftime("%Y-%m-%d"),
        "open": _num(r.open), "high": _num(r.high), "low": _num(r.low),
        "close": _num(r.close), "pct": _num(r.pct), "volume": _num(r.volume),
        "amount": _num(r.amount), "ma5": _num(r.ma5), "ma20": _num(r.ma20),
        "ma60": _num(r.ma60),
    } for r in df.itertuples(index=False)]
    return {"code": code, "name": sources.SYMBOLS[code]["name"],
            "count": len(bars), "bars": bars}


@server.tool()
def get_range_metrics(code: str, start: str, end: str) -> dict:
    """算某标的在 [start, end] 区间的指标：涨跌幅、最高、最低、最大回撤、年化波动、日均成交额、交易日根数。"""
    df = _slice(_load(code), start, end)
    if df.empty:
        raise ToolError(f"{code} 在 {start} ~ {end} 之间没有交易日")
    m = metrics.range_metrics(df)
    return {
        "code": code, "name": sources.SYMBOLS[code]["name"],
        "start": df["date"].iloc[0].strftime("%Y-%m-%d"),
        "end": df["date"].iloc[-1].strftime("%Y-%m-%d"),
        "ret": _num(m["ret"]), "high": _num(m["high"]), "low": _num(m["low"]),
        "mdd": _num(m["mdd"]), "vol": _num(m["vol"]),
        "avg_amount": _num(m["avg_amount"]), "bars": m["bars"],
    }


@server.tool()
def search_universe(market: str, keyword: str = "", limit: int = 50) -> list[dict]:
    """在已拉取的全市场清单里搜公司。market 为 A股 / 港股 / 美股，keyword 同时匹配代码和名称。"""
    if market not in ("A股", "港股", "美股"):
        raise ToolError(f"未知市场 {market}，可选：A股、港股、美股")
    return db.load_universe(market, keyword, limit).to_dict("records")


@server.tool()
def update_data(codes: list[str] | None = None) -> list[str]:
    """联网重拉行情并覆盖本地库。codes 缺省表示全部标的。串行、间隔 3 秒、失败不重试。"""
    return updater.refresh(codes)


if __name__ == "__main__":
    server.run()
