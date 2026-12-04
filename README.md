# 行情回看器（stock-viewer）

本地离线的 K 线回看工具。选标的、选时间，看图、看数、导出 CSV。

**它不是什么**：不是选股器，不是回测框架，不给买卖建议，不做评分。
页面上每一个像素都是你自己操作出来的结果。

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.68+-FF4B4B?logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-7.2+-3F4F75?logo=plotly&logoColor=white)

## 功能

- **K 线图**：红涨绿跌，MA5 / MA20 / MA60 可独立开关，成交量副图
- **两种视图**：自由区间（起止日期）、基准日前后（以某天为锚，前 N 根 + 后 M 根，竖虚线 + 淡黄底区分前后）
- **指示条**：区间涨跌幅、区间最高 / 最低、最大回撤、年化波动率、日均成交额、交易日根数
- **明细表**：当前区间全部数据，倒序展示，一键下载 CSV
- **标的池**：从全市场清单里挑公司加入，或直接按代码加入；支持 A 股 / 港股 / 美股
- **完全离线**：行情一次性拉全量落 SQLite，看图过程零网络请求

## 快速开始

```bash
git clone https://github.com/8079-debug/stock-viewer.git
cd stock-viewer

python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux

pip install -r requirements.txt

python scripts/fetch_data.py    # 首次拉取行情，写入 data/stock.db
streamlit run app.py            # 或直接双击 run.bat
```

> `data/stock.db` 未纳入版本库 —— 行情数据体积大且可随时重新生成。
> 首次运行必须执行 `scripts/fetch_data.py`，否则界面会提示「行情库为空」。

## 项目结构

```
├── app.py                 # 唯一入口，整个界面就这一个文件
├── core/
│   ├── db.py              # SQLite 建表 + 读写（symbols / bars / universe）
│   ├── sources.py         # 取数：新浪为主，东财备选
│   ├── metrics.py         # 区间涨跌幅、最大回撤、年化波动率
│   ├── pool.py            # 标的池增删，改写 symbols.json
│   ├── universe.py        # 全市场清单（A股 / 港股 / 美股）
│   └── updater.py         # 串行刷新池内全部标的
├── scripts/fetch_data.py  # 手动拉取历史行情
├── mcp_server.py          # MCP 工具接口（可选）
├── symbols.json           # 标的池配置
├── data/stock.db          # 行情库（.gitignore，本地生成）
├── run.bat                # Windows 双击启动
└── 方案设计.md            # 完整设计文档与取舍记录
```

## 数据源

| 源 | 状态 | 备注 |
|---|---|---|
| 新浪（经 akshare） | ✅ 唯一采用 | 稳定、无限流、免费无 key；不提供复权 |
| 东方财富 push2his | ⚠️ 备选 | 可提供前复权，连通性不稳定 |
| yfinance / stooq / 腾讯 / 网易 | ❌ | 限流、验证页或 WAF 拦截 |

**取数纪律**：串行、间隔 ≥ 3 秒、失败不重试。一次性拉全量后完全离线。

## 已知边界

1. 数据**不复权**，长区间涨跌幅会略低于真实持有收益（少了分红），看图不受影响
2. 数据**不是实时**的，是收盘后拉的日线，盘中看不到
3. 美股只有 2001 年至今（新浪源限制），不是全历史
4. 这是看数据的工具，图上没有任何买卖提示，也不该有

## 技术栈

Streamlit 单页 + Plotly + SQLite + akshare，Python 3.13。

详细设计取舍见 [方案设计.md](./方案设计.md)。
