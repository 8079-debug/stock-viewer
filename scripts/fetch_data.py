"""拉取全部标的行情并落地 SQLite。用法：python scripts/fetch_data.py [代码...]"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import db, sources  # noqa: E402

INTERVAL = 3.0  # 串行 + 间隔，避免触发限流


def main(codes: list[str]) -> None:
    codes = codes or list(sources.SYMBOLS)
    for i, code in enumerate(codes):
        meta = sources.SYMBOLS[code]
        print(f"[{i + 1}/{len(codes)}] {code} {meta['name']} 拉取中...", flush=True)
        try:
            df, src, adj = sources.fetch(code)
        except Exception as exc:  # noqa: BLE001
            print(f"    失败：{exc}", flush=True)
            continue
        n = db.save_bars(code, meta["name"], meta["market"], df, src, adj)
        print(f"    OK  {n} 根  {df['date'].iloc[0]} ~ {df['date'].iloc[-1]}  "
              f"源={src} 复权={adj}", flush=True)
        if i < len(codes) - 1:
            time.sleep(INTERVAL)


if __name__ == "__main__":
    main(sys.argv[1:])
