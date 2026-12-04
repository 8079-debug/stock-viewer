"""行情回看器 · 唯一入口。控制栏 → 图 → 指标条 → 明细表。

只做一件事：我操作，它显示我要的数据。不判断涨跌、不打分、不给建议。
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from core import db, metrics, pool, sources, universe, updater

st.set_page_config(page_title="行情回看器", layout="wide")

UP, DOWN = "#d62728", "#2ca02c"  # 红涨绿跌
MA_COLORS = {5: "#f2a900", 20: "#1f77b4", 60: "#9467bd"}
ADJUST_LABEL = {"none": "不复权", "qfq": "前复权"}
CURRENCY = {"A股": "元", "港股": "港元", "美股": "美元"}
VIEWS = ("自由区间", "基准日前后")
JOURNAL_PATH = db.DATA_DIR / "journal.csv"
JOURNAL_COLS = ["记录时间", "标的", "基准日", "方向", "预期幅度%", "备注"]


# ---------- 小工具 ----------

def fmt_pct(v: float | None) -> str:
    return "—" if v is None or pd.isna(v) else f"{v * 100:+.2f}%"


def fmt_price(v: float | None) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:.3f}"


def fmt_amount(v: float | None) -> str:
    if v is None or pd.isna(v):
        return "—"
    if v >= 1e8:
        return f"{v / 1e8:.2f}亿"
    return f"{v / 1e4:.0f}万"


def load_journal() -> pd.DataFrame:
    if not JOURNAL_PATH.exists():
        return pd.DataFrame(columns=JOURNAL_COLS)
    return pd.read_csv(JOURNAL_PATH, encoding="utf-8-sig")


def append_journal(row: dict) -> None:
    """整表重写（记录量很小），避免追加时反复写入 BOM 把文件弄坏。"""
    df = pd.concat([load_journal(), pd.DataFrame([row])], ignore_index=True)
    df.to_csv(JOURNAL_PATH, index=False, encoding="utf-8-sig")


def build_figure(win: pd.DataFrame, show_vol: bool, ma_flags: dict[int, bool],
                 log_y: bool, normalize: bool, base_idx: int | None) -> go.Figure:
    plot = win.copy()
    price_cols = ["open", "high", "low", "close"]
    ma_cols = [f"ma{w}" for w, on in ma_flags.items() if on]
    if normalize:
        factor = 100.0 / plot["close"].iloc[0]
        for col in price_cols + ma_cols:
            plot[col] = plot[col] * factor

    x = plot["date"].dt.strftime("%Y-%m-%d")
    rows = 2 if show_vol else 1
    fig = make_subplots(
        rows=rows, cols=1, shared_xaxes=True,
        row_heights=[3.5, 1] if show_vol else [1],
        vertical_spacing=0.03,
    )

    fig.add_trace(
        go.Candlestick(
            x=x, open=plot["open"], high=plot["high"],
            low=plot["low"], close=plot["close"], name="K线",
            increasing_line_color=UP, increasing_fillcolor=UP,
            decreasing_line_color=DOWN, decreasing_fillcolor=DOWN,
        ),
        row=1, col=1,
    )
    for w, on in ma_flags.items():
        if on:
            fig.add_trace(
                go.Scatter(x=x, y=plot[f"ma{w}"], name=f"MA{w}", mode="lines",
                           line=dict(width=1.2, color=MA_COLORS[w])),
                row=1, col=1,
            )
    if show_vol:
        colors = [UP if c >= o else DOWN
                  for o, c in zip(plot["open"], plot["close"])]
        fig.add_trace(
            go.Bar(x=x, y=plot["volume"], name="成交量",
                   marker_color=colors, showlegend=False),
            row=2, col=1,
        )

    if base_idx is not None:
        fig.add_shape(type="line", x0=base_idx, x1=base_idx, yref="paper", y0=0, y1=1,
                      line=dict(dash="dash", color="#444", width=1))
        fig.add_shape(type="rect", x0=base_idx + 0.5, x1=len(plot) - 0.5,
                      yref="paper", y0=0, y1=1, layer="below",
                      fillcolor="rgba(255, 205, 80, 0.18)", line_width=0)

    step = max(1, len(plot) // 10)
    tick_idx = list(range(0, len(plot), step))
    tick_text = [x.iloc[i][:7] for i in tick_idx]  # 刻度只标到月份

    for r in range(1, rows + 1):
        fig.update_xaxes(type="category", tickmode="array", tickvals=tick_idx,
                         ticktext=tick_text, showgrid=False, row=r, col=1)
    fig.update_yaxes(title_text="归一化（首日收盘=100）" if normalize else "价格",
                     type="log" if log_y else "linear",
                     gridcolor="rgba(0,0,0,0.06)", row=1, col=1)
    if show_vol:
        fig.update_yaxes(title_text="成交量", gridcolor="rgba(0,0,0,0.06)", row=2, col=1)

    fig.update_layout(
        height=620,
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis_rangeslider_visible=False,
        dragmode="zoom",
        hovermode="closest",
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
        plot_bgcolor="white",
    )
    return fig


# ---------- 页面 ----------

symbols = db.list_symbols()
h1, h2, h3 = st.columns([2, 2.4, 0.8])
h1.markdown("### 行情回看器")
h3.write("")
update_clicked = h3.button("更新数据", help="串行重拉池子里全部标的，间隔 3 秒，失败不重试")
if update_clicked:
    with st.spinner("正在更新数据…"):
        logs = updater.refresh()
    st.info("  \n".join(logs))
    symbols = db.list_symbols()  # 拉完再取一次，新标的才会出现在下面的下拉里

if symbols.empty:
    st.error("行情库为空。先运行一次 `python scripts/fetch_data.py` 把历史拉下来。")
    st.stop()

code_to_name = dict(zip(symbols["code"], symbols["name"]))
# 顺序按方案里的标的清单，库里多出来的排后面
codes = [c for c in sources.SYMBOLS if c in code_to_name]
codes += [c for c in symbols["code"] if c not in codes]

# 控制栏：一行放下，全部即时生效，不等按钮
c1, c2, c3, c4, c5 = st.columns([1.2, 1, 1, 1, 1])
code = c1.selectbox("标的", codes, format_func=lambda c: f"{code_to_name[c]}（{c}）")
view = c2.selectbox("视图", VIEWS)

df_all = metrics.add_indicators(db.load_bars(code))
if df_all.empty:
    st.warning(f"{code} 没有行情数据。")
    st.stop()

first_date = df_all["date"].iloc[0].date()
last_date = df_all["date"].iloc[-1].date()
row = symbols[symbols["code"] == code].iloc[0]
h2.markdown(
    f"<div style='text-align:right;padding-top:18px;color:#666'>"
    f"数据截至 {last_date} · 本地离线 · 复权：{ADJUST_LABEL.get(row['adjust'], row['adjust'])}</div>",
    unsafe_allow_html=True,
)

base_idx = None
if view == "自由区间":
    d_start = c3.date_input("起", value=max(first_date, date(last_date.year - 2, last_date.month, 1)),
                            min_value=first_date, max_value=last_date, key=f"start_{code}")
    d_end = c4.date_input("止", value=last_date,
                          min_value=first_date, max_value=last_date, key=f"end_{code}")
    win = df_all[(df_all["date"] >= pd.Timestamp(d_start)) &
                 (df_all["date"] <= pd.Timestamp(d_end))]
else:
    anchor_pos = max(0, len(df_all) - 1 - 120)
    d_base = c3.date_input("基准日", value=df_all["date"].iloc[anchor_pos].date(),
                           min_value=first_date, max_value=last_date, key=f"base_{code}")
    n_before = c4.number_input("前 N 根", min_value=0, max_value=500, value=60, step=5)
    n_after = c5.number_input("后 M 根", min_value=0, max_value=500, value=60, step=5)
    pos = int(df_all["date"].searchsorted(pd.Timestamp(d_base), side="right")) - 1
    pos = max(0, pos)
    lo = max(0, pos - int(n_before))
    hi = min(len(df_all), pos + int(n_after) + 1)
    win = df_all.iloc[lo:hi]
    base_idx = pos - lo
    if df_all["date"].iloc[pos].date() != d_base:
        st.caption(f"{d_base} 不是交易日，基准日已取其之前最近的交易日 "
                   f"{df_all['date'].iloc[pos].date()}。")

with st.expander("更多设置"):
    s1, s2, s3, s4, s5, s6 = st.columns(6)
    ma_flags = {
        5: s1.checkbox("MA5", value=True),
        20: s2.checkbox("MA20", value=True),
        60: s3.checkbox("MA60", value=True),
    }
    show_vol = s4.checkbox("成交量", value=True)
    log_y = s5.checkbox("对数坐标", value=False)
    normalize = s6.checkbox("归一化到 100", value=False)

if win.empty:
    st.warning("这个区间里没有交易日。检查一下起止日期。")
    st.stop()

# 图
st.plotly_chart(
    build_figure(win, show_vol, ma_flags, log_y, normalize, base_idx),
    width="stretch",
    config={"scrollZoom": True, "displaylogo": False},
)

# 指标条
m = metrics.range_metrics(win)
k = st.columns(7)
k[0].metric("区间涨跌幅", fmt_pct(m["ret"]))
k[1].metric("区间最高", fmt_price(m["high"]))
k[2].metric("区间最低", fmt_price(m["low"]))
k[3].metric("最大回撤", fmt_pct(m["mdd"]))
k[4].metric("年化波动", fmt_pct(m["vol"]))
k[5].metric(f"日均成交额（{CURRENCY.get(row['market'], '元')}）", fmt_amount(m["avg_amount"]))
k[6].metric("交易日", f"{m['bars']} 根")

# 明细表
table = win[["date", "open", "high", "low", "close", "pct", "volume", "amount"]].copy()
table["date"] = table["date"].dt.strftime("%Y-%m-%d")
table = table.sort_values("date", ascending=False).rename(columns={
    "date": "日期", "open": "开", "high": "高", "low": "低", "close": "收",
    "pct": "涨跌%", "volume": "成交量", "amount": "成交额",
})

t1, t2 = st.columns([5, 1])
t1.markdown("#### 明细表")
t2.write("")
t2.download_button(
    "下载 CSV",
    data=table.to_csv(index=False).encode("utf-8-sig"),
    file_name=f"{code}_{table['日期'].iloc[-1]}_{table['日期'].iloc[0]}.csv",
    mime="text/csv",
)
st.dataframe(table, width="stretch", hide_index=True, height=420)

# 标的池：从全市场清单里挑公司加入，或按代码直接加；删掉会连行情一起清
with st.expander("标的池（加公司 / 删公司）"):
    p1, p2 = st.columns([1, 3])
    if p1.button("拉取全市场清单"):
        with st.spinner("正在拉清单（A股约 1 分钟，港股约 40 秒，美股按页拉更久）…"):
            st.info("  \n".join(universe.refresh()))
    p2.caption(f"清单现有：{db.count_universe() or '空，先拉一次'}　·　"
               f"加入池子后点右上角「更新数据」拉行情")

    market = st.radio("市场", list(universe.MARKETS), horizontal=True)
    keyword = st.text_input("搜索代码或名称", key=f"kw_{market}")
    uni = db.load_universe(market, keyword)
    if uni.empty:
        st.caption("没有匹配的公司。")
    else:
        name_of = dict(zip(uni["code"], uni["name"]))
        picked = st.multiselect("选要加入的公司", uni["code"],
                                format_func=lambda c: f"{c} {name_of[c]}",
                                key=f"pick_{market}_{keyword}")
        if st.button(f"加入池子（{len(picked)}）", disabled=not picked):
            for c in picked:
                pool.add(c, name_of[c], market, kind="stock")
            st.success(f"已加入 {len(picked)} 只，点右上角「更新数据」拉行情。")
            st.rerun()

    m1, m2, m3, m4 = st.columns([1.2, 1.5, 1, 1])
    add_code = m1.text_input("按代码加", placeholder="600519 / AAPL")
    add_name = m2.text_input("名称（可空）")
    add_kind = m3.selectbox("类型", list(pool.KINDS))
    m4.write("")
    if m4.button("加入", disabled=not add_code.strip()):
        code_in = add_code.strip()
        hit = db.load_universe(market, code_in, limit=50)
        hit = hit[hit["code"] == code_in]
        name_in = add_name.strip() or (hit["name"].iloc[0] if not hit.empty else code_in)
        try:
            pool.add(code_in, name_in, market, kind=add_kind)
            st.success(f"已加入 {code_in} {name_in}，点右上角「更新数据」拉行情。")
            st.rerun()
        except ValueError as exc:
            st.warning(str(exc))

    st.divider()
    bars_of = dict(zip(symbols["code"], symbols["bars"]))
    for mkt in sorted({m["market"] for m in sources.SYMBOLS.values()}):
        st.caption(f"**{mkt}**")
        for sym, meta in sources.SYMBOLS.items():
            if meta["market"] != mkt:
                continue
            c1, c2 = st.columns([5, 1])
            c1.write(f"{sym} {meta['name']} · {int(bars_of.get(sym, 0) or 0)} 根")
            if c2.button("删除", key=f"del_{sym}"):
                pool.remove(sym)
                st.rerun()

# 判断记录：只记我写下的判断，不打分、不评判
with st.expander("判断记录（记一笔，追加到 data/journal.csv）"):
    with st.form("journal", clear_on_submit=True):
        j1, j2, j3, j4, j5 = st.columns([1.2, 1, 1, 1, 2])
        j_code = j1.selectbox("标的", codes,
                              index=codes.index(code) if code in codes else 0,
                              format_func=lambda c: f"{code_to_name[c]}（{c}）")
        j_base = j2.date_input("基准日", value=last_date,
                               min_value=first_date, max_value=last_date)
        j_dir = j3.selectbox("方向", ["看涨", "看跌"])
        j_expect = j4.number_input("预期幅度 %", min_value=0.0, max_value=100.0,
                                   value=5.0, step=0.5)
        j_note = j5.text_input("备注", placeholder="为什么这么看（可空）")
        if st.form_submit_button("记一笔"):
            append_journal({
                "记录时间": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
                "标的": j_code,
                "基准日": j_base.strftime("%Y-%m-%d"),
                "方向": j_dir,
                "预期幅度%": j_expect,
                "备注": j_note,
            })
            st.success("已记一笔。")

    journal = load_journal()
    if journal.empty:
        st.caption("还没有记录。")
    else:
        st.dataframe(journal.iloc[::-1], width="stretch", hide_index=True)
