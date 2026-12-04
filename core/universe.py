"""全市场清单：只存代码和名称，供页面挑选；行情由「更新数据」按池子拉。"""
from __future__ import annotations

import pandas as pd

from core import db

MARKETS = ("A股", "港股", "美股")
US_PAGES = 50  # 新浪美股清单每页 20 只，全量几百页太慢且容易封 IP


def _fetch_cn() -> tuple[pd.DataFrame, str]:
    """沪深京 A 股列表（交易所官方清单），不含 ETF。四个接口分开拉，慢的不拖累其他。"""
    import akshare as ak

    parts = []
    for symbol in ("主板A股", "科创板"):
        sh = ak.stock_info_sh_name_code(symbol=symbol)
        parts.append(sh.rename(columns={"证券代码": "code", "证券简称": "name"})[["code", "name"]])
    sz = ak.stock_info_sz_name_code(symbol="A股列表")
    parts.append(sz.rename(columns={"A股代码": "code", "A股简称": "name"})[["code", "name"]])
    bj = ak.stock_info_bj_name_code()
    parts.append(bj.rename(columns={"证券代码": "code", "证券简称": "name"})[["code", "name"]])
    return pd.concat(parts, ignore_index=True), ""


def _fetch_hk() -> tuple[pd.DataFrame, str]:
    """新浪港股实时清单（约 2800 只），中文名优先。"""
    import akshare as ak

    df = ak.stock_hk_spot_sina()
    names = [str(c).strip() or str(e).strip()
             for c, e in zip(df["中文名称"].fillna(""), df["英文名称"].fillna(""))]
    return pd.DataFrame({"code": df["代码"].astype(str).str.zfill(5), "name": names}), ""


def _fetch_us(max_pages: int = US_PAGES) -> tuple[pd.DataFrame, str]:
    """新浪美股清单，中文名优先，没有就用英文名。只拉前 max_pages 页。"""
    from akshare.stock.quote.stock_us_sina import _us_list_js_code, _us_list_page

    js = _us_list_js_code()
    first = _us_list_page(js, 1)
    total = -(-int(first["count"]) // 20)
    rows = list(first["data"])
    for page in range(2, min(total, max_pages) + 1):
        rows += _us_list_page(js, page)["data"]
    df = pd.DataFrame(rows)
    names = [str(c).strip() or str(e).strip()
             for c, e in zip(df["cname"].fillna(""), df["name"].fillna(""))]
    out = pd.DataFrame({"code": df["symbol"].astype(str).str.upper(), "name": names})
    note = "" if total <= max_pages else f"（只拉了前 {max_pages} 页，共 {total} 页）"
    return out, note


def refresh(markets: tuple[str, ...] = MARKETS, us_pages: int = US_PAGES) -> list[str]:
    """重拉指定市场的清单并覆盖落库。失败立刻停手，不重试。"""
    logs = []
    for market in markets:
        try:
            if market == "A股":
                df, note = _fetch_cn()
            elif market == "港股":
                df, note = _fetch_hk()
            else:
                df, note = _fetch_us(us_pages)
            df = df.dropna(subset=["code", "name"]).drop_duplicates(subset=["code"])
            logs.append(f"{market}：{db.save_universe(market, df)} 只{note}")
        except Exception as exc:  # noqa: BLE001 网络原因多样，失败即停手
            logs.append(f"{market}：失败（{type(exc).__name__} {str(exc)[:60]}）")
    return logs
