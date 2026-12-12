from __future__ import annotations

GRADE_RANK = {"A": 0, "B": 1, "C": 2, "watch": 3}

#: 这套分析认可的最低盈亏比。它同时是**仓位计算器**的默认门槛（`position_service` 的 `min_rr`
#: 没有任何调用方覆盖它），所以两处共用一个数——分成两份字面量的表现是改一处、另一处仍然按旧门槛判。
MIN_PLAN_RR = 1.2

TECH_SOURCES_ALL = {"candles", "volume_profile", "trade_activity"}

SENTIMENT_SOURCES_ALL = {
    "funding_rate",
    "open_interest",
    "global_long_short_ratio",
    "taker_buy_sell_ratio",
    "top_trader_account_ratio",
    "top_trader_position_ratio",
}

#: 主动买卖流与平均单笔规模的窗口（根）。20 根＝一屏左右，与 `OBV_CHANGE_BARS` 同一口径；
#: `previous` 取紧邻的前一段同长度窗口，所以一次读数最多吃掉 40 根。
TAKER_FLOW_BARS = 20

#: 一个窗口里至少多少根带 taker/trade_count/quote_volume 字段才给读数。
#:
#: 实时流写下的行只有 OHLCV（`market_stream_service`），库里靠 REST 回填的 `COALESCE` 补；
#: 最后一根已收盘行仍可能带着空的可选字段。缺 4 根以上就不给读数，因为缺的可能正是主动流最重
#: 的那几根；16/20 起照常给，但覆盖度会随读数一起写出去。
TAKER_FLOW_MIN_COVERAGE_BARS = 16

# 「最近几个摆动点」是 `market_facts` 的**呈现**口径，不是结构算法的一部分：`pivots` 引擎给全量，
# 两处消费者（`price_volume.find_swing_points` 与 `technical_analysis_service._window_swings`）
# 各自截这一刀。把它写进算法就等于让每一次分析都悄悄看不到较早的结构。
SWING_POINT_LIMIT = 5

#: 一条背离读数要"还在当下"允许的最大年龄（根）。超过它的读数只是历史背景。
#:
#: 起点 30 根：日线上约一个月的交易时段，也是"这波动能的对比还算新鲜"的直觉边界。它是一个
#: **可下调的预算式常量**——读数本来就各自带着 `bars_since_right`，这里只是决定"多老的才够不上
#: 提示"，而不是替读者判断那条读数重不重要。
DIVERGENCE_OPPOSITION_MAX_AGE_BARS = 30

# === 宽视野目标 ===
#: 慢摆动的半宽 = max(最小, 根数 // 这个除数)；600 根给 10，短窗口退到 5。
#: 它与近端 `_window_swings` 的宽度**不是同一个**：近端要灵敏，宽目标要稳。
WIDE_SWING_MIN_WIDTH = 5
WIDE_SWING_DIVISOR = 60

#: 每个来源最多保留几个主要摆动点；少到这个数以下，宽目标就会开始漏掉月线周期的高点。
MAJOR_SWING_LIMIT = 12

#: 整数关在锚点上下各取几个步长（步长随价格量级自适应）。
ROUND_LEVEL_STEPS = 8

#: "宽目标"的距离门槛：至少 `1.5 × 近端目标距离`，且至少 `2 × ATR`，取更严的那个。
WIDE_TARGET_DISTANCE_MULTIPLE = 1.5
WIDE_TARGET_ATR_MULTIPLE = 2.0
#: 一张趋势方案最多带几个目标；报告会逐项显示，太多只是噪音。6 个足以让主目标、
#: 近邻结构位、主目标附近的整数关同时在场。
WIDE_TARGET_LADDER_LIMIT = 6

#: 突破/失败反转的确认阈值（×ATR）与观察窗（根）。它们只决定"何时算触发"，
#: 不替模型判断该不该做。
BREAKOUT_CONFIRMATION_ATR = 0.3
RETEST_MAX_BARS = 10
FAILURE_MAX_BARS = 5

# === 箱体结构 ===
#: 触碰判定：影线进入带边这个 ATR 倍数以内算一次触碰。
SEGMENT_TOUCH_ATR = 0.1
#: 贴边判定：收盘离带边这么近算"在边上"，不是箱内。
SEGMENT_EDGE_ATR = 0.2
#: 离开箱体的回看窗（根）：更早的离开属于上一段，不在这里冒充当下。
SEGMENT_DEPARTURE_MAX_BARS = 60
#: 参考周期箱体的根数：只用来回答"在那个周期箱体的哪一侧"。
SEGMENT_REFERENCE_BARS = 20
#: 箱体宽度低于这个 ATR 倍数时记一条"太窄"的注记；不改判据。
SEGMENT_MIN_BOX_ATR = 1.0

# === 目标地图 ===
#: TP1/TP2/runner 之间至少隔这么多 ATR。小于它的两档只是同一个结构位；
#: 与宽阶梯去重用的 0.1 ATR 是同一把尺，避免"去重时算一档、换角色时又算两档"。
PLAN_MAP_MIN_GAP_ATR = 0.1
#: 未触发条件单选 TP1 时的最小结构距离（×ATR），过滤 0.25 ATR 级噪声近端位。
AWAITING_TP1_MIN_ATR = 1.0
#: 现价复核时距止损的最小噪声下限（×ATR），低于此值禁止输出分母坍缩制造的虚高现价赔率。
LIVE_STOP_MIN_ATR = 0.5
#: 已收盘突破但未回抽时，若价格已沿突破方向跑飞超过此距离（×ATR 或相对百分比）则判错过回抽。
RETEST_RUNAWAY_ATR = 1.5
RETEST_RUNAWAY_PCT = 0.08
