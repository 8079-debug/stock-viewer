"""行情取数：新浪（不复权）为主，东财（前复权）仅作备选。

2026-12-04 实测：本网络下东财 push2his 连不上（RemoteDisconnected），
新浪是唯一稳定可用的免费源，所以默认走新浪，不自动去撞东财。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

SYMBOLS_PATH = Path(__file__).resolve().parent.parent / "symbols.json"


def load_symbols() -> dict[str, dict]:
    """标的清单在 symbols.json，加标的不用改代码。

    字段：name 名称 / market 市场 / em 东财 secid / sina 新浪 symbol。
    """
    with open(SYMBOLS_PATH, encoding="utf-8") as f:
        return json.load(f)


SYMBOLS: dict[str, dict] = load_symbols()

_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Referer": "https://quote.eastmoney.com/",
}

_EM_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
_US_SINA_URL = "https://finance.sina.com.cn/staticdata/us/{symbol}"


def fetch_eastmoney(secid: str, timeout: int = 12) -> pd.DataFrame:
    """东财日线，fqt=1 前复权。返回列：date open high low close volume amount"""
    params = {
        "secid": secid, "klt": "101", "fqt": "1", "beg": "0", "end": "20500101",
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57",
    }
    r = requests.get(_EM_URL, params=params, headers=_HEADERS, timeout=timeout)
    r.raise_for_status()
    payload = r.json()
    data = payload.get("data") or {}
    klines = data.get("klines") or []
    if not klines:
        raise RuntimeError("东财返回空数据")
    rows = []
    for line in klines:
        # 注意：东财顺序是 日期,开,收,高,低,量,额
        d, o, c, h, l, v, a = line.split(",")[:7]
        rows.append((d, float(o), float(h), float(l), float(c), float(v), float(a)))
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume", "amount"])
    return _validate(df)


def fetch_sina_us(symbol: str, timeout: int = 20) -> pd.DataFrame:
    """新浪美股日线（不复权），直接解码静态数据文件。

    不用 akshare 的 stock_us_hist_sina：它的封装里 `del data_df["amount"]`，
    会把成交额整列丢掉，这里自己解码才能拿到 amount（单位：美元）。
    """
    import py_mini_racer
    from akshare.stock.quote.stock_us_sina import zh_js_decode

    r = requests.get(_US_SINA_URL.format(symbol=symbol), headers=_HEADERS, timeout=timeout)
    r.raise_for_status()
    js = py_mini_racer.MiniRacer()
    js.eval(zh_js_decode)
    payload = r.text.split("=")[1].split(";")[0].replace('"', "")
    df = pd.DataFrame(js.call("d", payload))
    return _clean(df)


def fetch_sina_hk(symbol: str) -> pd.DataFrame:
    """新浪港股日线（不复权），自带成交额（单位港元）。"""
    import akshare as ak

    raw = ak.stock_hk_hist_sina(symbol=symbol, adjust="")
    return _clean(raw[["date", "open", "high", "low", "close", "volume", "amount"]])


def fetch_sina_cn(symbol: str, kind: str = "etf") -> pd.DataFrame:
    """新浪 A 股日线（不复权）。ETF 走基金接口，个股走股票接口，都自带成交额。"""
    import akshare as ak

    if kind == "stock":
        raw = ak.stock_zh_a_hist_sina(symbol=symbol, adjust="")
    else:
        raw = ak.fund_etf_hist_sina(symbol=symbol)
    return _clean(raw[["date", "open", "high", "low", "close", "volume", "amount"]])


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    for col in ("open", "high", "low", "close", "volume", "amount"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"])
    return _validate(df)


def _validate(df: pd.DataFrame) -> pd.DataFrame:
    """校验 OHLC 逻辑，顺手清掉脏行。"""
    bad = df[(df["high"] < df[["open", "close"]].max(axis=1) - 1e-6) |
             (df["low"] > df[["open", "close"]].min(axis=1) + 1e-6)]
    if len(bad):
        df = df.drop(bad.index)
    return df.sort_values("date").reset_index(drop=True)


def fetch(code: str, prefer: str = "sina") -> tuple[pd.DataFrame, str, str]:
    """取单个标的。返回 (df, 数据源, 复权状态)。"""
    meta = SYMBOLS[code]
    order = ["em", "sina"] if prefer == "em" else ["sina", "em"]
    if not meta.get("em"):  # 美股个股推不出东财 secid，不去撞东财
        order = [s for s in order if s != "em"]
    errors = []
    for src in order:
        try:
            if src == "em":
                return fetch_eastmoney(meta["em"]), "eastmoney", "qfq"
            if meta["market"] == "美股":
                return fetch_sina_us(meta["sina"]), "sina", "none"
            if meta["market"] == "港股":
                return fetch_sina_hk(meta["sina"]), "sina", "none"
            return fetch_sina_cn(meta["sina"], meta.get("kind", "etf")), "sina", "none"
        except Exception as exc:  # noqa: BLE001 网络原因多样，统一降级
            errors.append(f"{src}: {type(exc).__name__} {str(exc)[:80]}")
            time.sleep(1)
    raise RuntimeError(f"{code} 数据源都失败 -> " + " | ".join(errors))
