"""把取数结果落库：页面上的「更新数据」和 MCP 的更新工具都走这里。"""
from __future__ import annotations

import time

from core import db, sources

INTERVAL = 3.0  # 串行 + 间隔，避免触发限流


def refresh(codes: list[str] | None = None, interval: float = INTERVAL) -> list[str]:
    """逐个重拉并覆盖落库。失败立刻停手，不重试（重试会延长限流）。"""
    codes = codes or list(sources.SYMBOLS)
    logs = []
    for i, code in enumerate(codes):
        meta = sources.SYMBOLS[code]
        try:
            df, src, adj = sources.fetch(code)
            n = db.save_bars(code, meta["name"], meta["market"], df, src, adj)
            logs.append(f"{code} {meta['name']}：{n} 根，{df['date'].iloc[0]} ~ "
                        f"{df['date'].iloc[-1]}，源 {src}，复权 {adj}")
        except Exception as exc:  # noqa: BLE001 网络原因多样，失败即停手
            logs.append(f"{code} {meta['name']}：失败（{type(exc).__name__} {str(exc)[:60]}）")
        if i < len(codes) - 1:
            time.sleep(interval)
    return logs
