"""区间指标：永远只描述当前这张图，不跨标的、不跨区间累计。"""
from __future__ import annotations

import math

import pandas as pd

TRADING_DAYS = 252
MA_WINDOWS = (5, 20, 60)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """在全量历史上算均线和日涨跌%，之后无论切哪个区间都直接可用。"""
    out = df.copy()
    for w in MA_WINDOWS:
        out[f"ma{w}"] = out["close"].rolling(w, min_periods=w).mean()
    out["pct"] = out["close"].pct_change() * 100
    return out


def range_metrics(df: pd.DataFrame) -> dict:
    """基于当前显示区间实时算。df 需已按日期升序。"""
    if df.empty:
        return {}
    close = df["close"]
    rets = close.pct_change().dropna()
    # 成交额为 0 表示源里没有这个字段（新浪美股 2017-07-11 之前就是空的），按缺失处理
    amount = df["amount"]
    amount = amount[amount > 0]
    return {
        "ret": close.iloc[-1] / close.iloc[0] - 1,
        "high": float(close.max()),
        "low": float(close.min()),
        "mdd": float((close / close.cummax() - 1).min()),
        "vol": float(rets.std(ddof=1) * math.sqrt(TRADING_DAYS)) if len(rets) > 1 else float("nan"),
        "avg_amount": float(amount.mean()) if len(amount) else None,
        "bars": int(len(df)),
    }
