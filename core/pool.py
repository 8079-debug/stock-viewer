"""标的池：symbols.json 记录「我要看的标的」，增删都改它并同步本地库。"""
from __future__ import annotations

import json

from core import db, sources

KINDS = ("stock", "etf")


def sina_symbol(code: str, market: str) -> str:
    """按代码推新浪 symbol：港股/美股直接用代码，A股 92/4/8 开头北交所、6/9 开头沪市、其余深市。"""
    if market in ("港股", "美股"):
        return code.upper()
    if code.startswith(("92", "4", "8")):
        return f"bj{code}"
    if code.startswith(("6", "9")):
        return f"sh{code}"
    return f"sz{code}"


def em_secid(code: str, market: str, sina: str) -> str | None:
    """东财 secid 只对 A 股可靠；港股/美股留空，取数时跳过东财分支。"""
    if market in ("港股", "美股"):
        return None
    return f"{'1' if sina.startswith('sh') else '0'}.{code}"


def _write(symbols: dict[str, dict]) -> None:
    with open(sources.SYMBOLS_PATH, "w", encoding="utf-8") as f:
        json.dump(symbols, f, ensure_ascii=False, indent=2)


def add(code: str, name: str, market: str, kind: str = "stock") -> dict:
    """加入池子（只写配置，行情要靠「更新数据」拉）。"""
    code = code.strip()
    if code in sources.SYMBOLS:
        raise ValueError(f"{code} 已经在池子里了")
    sina = sina_symbol(code, market)
    meta = {"name": name.strip() or code, "market": market, "kind": kind,
            "em": em_secid(code, market, sina), "sina": sina}
    sources.SYMBOLS[code] = meta
    _write(sources.SYMBOLS)
    return meta


def remove(code: str) -> None:
    """从池子里删掉，并清掉它的行情和元数据。"""
    if sources.SYMBOLS.pop(code, None) is not None:
        _write(sources.SYMBOLS)
    db.delete_symbol(code)
