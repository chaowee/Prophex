"""行情数据（覆盖检查 + 显式下载）的 API 契约：请求体、覆盖视图、任务进度。

状态取值只有四个（`pending` / `running` / `done` / `failed`）加任务级的 `cancelled`，
**不编码原因**：某个 `(交易对, 周期)` 为什么没下成，答案在 `error` 里——那是上游的原话，
前端要显示的是服务端自己的说法，这里不翻译也不复述。

三个"缺省"必须分得清，它们说的是三件不同的事：

- `file_bytes = None`：这个交易对**还没有库文件**（"还没下过"不等于"0 字节"）；
- `missing_bars = None`：**无法判定**（没有台账就没有"该有多少根"这个分母）；
- `missing_bars = 0`：有台账且账上不缺——这才是一个结论。

覆盖项里另有一个"上游起点"（`earliest_known_epoch`）：`None` = **还没探测过**（不是"上游没有
更旧的"）——它与 `covered_from` 是两个问题，前者说上游那边最早能取到哪一根，后者说我们取到过
哪里。下载与覆盖的账都靠它才还得了清（见 `market_download_service`）。

覆盖项里的 `window_depth` 是**另一个窗口**的口径：`missing_bars` 数"已下过的那一段
之内"的洞，`window_depth` 数"分析要用的那 600 根"。同一份台账在两处给不同的数不是矛盾——
一个是"这一段下全了吗"，一个是"这次分析够不够用"。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from prophex_gateway.contracts.generated import (
    MARKET_DATA_BARS_MAX,
    MARKET_DATA_BARS_MIN,
    WATCHLIST_MAX_SYMBOLS,
    DownloadDepthPreset,
)

#: 深度预设的毫秒数；`None` = "能取多深取多深"（起点为 0，取到上游历史耗尽为止）。
#: 与 `contracts/generated.py` 的 `DownloadDepthPreset` 保持同一真源。
DOWNLOAD_DEPTH_PRESETS: dict[str, int | None] = {
    "1y": 365 * 24 * 60 * 60 * 1000,
    "3y": 3 * 365 * 24 * 60 * 60 * 1000,
    "all": None,
}

DownloadEntryStatus = Literal["pending", "running", "done", "failed"]

DownloadJobStatus = Literal["pending", "running", "done", "failed", "cancelled"]


class MarketDataDepth(BaseModel):
    """下载深度：**必选**，且三者恰有其一（不设默认值——历史留多久由用户每次自己选）。

    按根数下（`bars`）是相对**每个周期各自的根数**：同一个数字在 15m 与 1w 上是完全不同的
    时间跨度，所以它只在服务层按 `TIMEFRAME_MS` 展开，不在这里折算。
    """

    model_config = ConfigDict(extra="forbid")

    preset: DownloadDepthPreset | None = None
    #: 上界 1,000,000 根是一道防呆闸：15m 的一百万根约 28 年，再往上只会把一次误输变成
    #: 一场停不下来的下载（预算与取消仍然有效，但不该让人需要它们来兜底）。
    bars: int | None = Field(default=None, ge=MARKET_DATA_BARS_MIN, le=MARKET_DATA_BARS_MAX)
    start_epoch: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _exactly_one(self) -> MarketDataDepth:
        chosen = (self.preset, self.bars, self.start_epoch)
        if sum(value is not None for value in chosen) != 1:
            raise ValueError("depth 必须且只能给出 preset / bars / start_epoch 之一")
        return self


class MarketDataWindowDepth(BaseModel):
    """分析窗口口径：这次分析要多少根、库里实得多少、其中上游拿不到多少。

    `requested_bars - available_bars` 是总缺口；`unreachable_bars` 是缺口里落在上游起点
    **之前**的那部分——上游根本没有那几根，所以它们构不成"再去补"的理由。
    三态照旧：覆盖项没有这份读数（没有台账）时整个字段是 `None`，不编成 0。
    """

    model_config = ConfigDict(extra="forbid")

    requested_bars: int
    #: 窗口里**库里实得**多少根。
    available_bars: int
    #: 缺口里落在上游起点之外、物理上拿不到的根数。上游起点未知时恒为 0（未知 ≠ 上游没有）。
    unreachable_bars: int
    #: 缺口里"上游已核实为空"的根数（`unreachable_bars` 的一部分，单列供文案区分原因）。
    upstream_empty_bars: int = 0


class MarketDataCoverageEntry(BaseModel):
    """某个周期在库里的覆盖情况（epoch ms，闭区间）。"""

    model_config = ConfigDict(extra="forbid")

    timeframe: str
    covered_from: int | None = None
    covered_to: int | None = None
    #: None = 无法判定（没有台账）；数字才是结论，0 表示"账上不缺"。
    missing_bars: int | None = None
    #: 已下过的那一段里"上游已核实为空"的根数；None = 无法判定（没有台账）。
    #: 它不并入可补欠账——上游没有的东西再下也下不到。
    upstream_empty_bars: int | None = None
    #: 上游历史起点（这个周期上游最早能取到哪一根，epoch ms）。None = **还没探测过**——它不等于
    #: "上游没有更旧的"，两者不能混（同 `coverage.CoverageRecord` 的字段说明）。
    earliest_known_epoch: int | None = None
    #: 分析窗口口径（见 `MarketDataWindowDepth`）。None = 无法判定（没有台账）。
    window_depth: MarketDataWindowDepth | None = None


class MarketDataCoverage(BaseModel):
    """一个自选交易对的占用与逐周期覆盖。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    #: None = 还没有库文件（读路径不会创建文件，所以它确实不存在）。
    file_bytes: int | None = None
    timeframes: list[MarketDataCoverageEntry]


class MarketDataEarliestKnownRequest(BaseModel):
    """`POST /market-data/earliest-known` 的请求体：重探一个 `(交易对, 周期)` 的上游起点。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str


class MarketDataEarliestKnownProbe(BaseModel):
    """重探一个 `(交易对, 周期)` 的上游起点之后拿到的两个事实。

    `probed` = **这次问到了没有**：`False` = 上游报错/超时/返回空——那是"没有结论"，不是
    "上游没有更旧的"（同 `earliest_known_epoch = None` 的约定）。`probed_earliest_epoch` 是
    这次问到的值；`earliest_known_epoch` 是**台账此刻**的值——写库只往更早写，所以它可能比
    这次问到的更早，那是保留更早的事实，不是不一致。
    """

    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    probed: bool
    probed_earliest_epoch: int | None = None
    earliest_known_epoch: int | None = None


class MarketDownloadEntry(BaseModel):
    """一个 `(交易对, 周期)` 段的进度。`error` 是上游错误原话，未改写。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    status: DownloadEntryStatus = "pending"
    #: 这一段要补的区间（epoch ms，闭区间）；端点按周期对齐到"最后一根已关盘"。
    start_epoch: int
    end_epoch: int
    #: 尝试之后账上的跨度。
    covered_from: int | None = None
    covered_to: int | None = None
    #: 这一段区间内账上仍缺多少根。
    missing_bars: int = 0
    #: 本次任务为这一段取到了多少根（按台账推进量算，重发已在库的区间就是 0）。
    fetched_bars: int = 0
    error: str | None = None


class MarketDownloadJob(BaseModel):
    """一个下载任务的整体进度（内存态：网关重启后旧 job_id 一律未知）。"""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    status: DownloadJobStatus = "pending"
    entries: list[MarketDownloadEntry]
    created_at: datetime
    updated_at: datetime


class MarketDownloadRequest(BaseModel):
    """`POST /market-data/downloads` 的请求体。"""

    model_config = ConfigDict(extra="forbid")

    #: 与自选上限同一个数：下载只针对自选，超过自选规模的一次请求在语义上就不成立。
    symbols: list[str] = Field(min_length=1, max_length=WATCHLIST_MAX_SYMBOLS)
    timeframes: list[str] = Field(min_length=1)
    depth: MarketDataDepth


class MarketStoreEntry(BaseModel):
    """一个交易对行情库在本机的实际占用（主库 + WAL/SHM 旁文件）。

    `in_watchlist = false` 不是异常：移出自选后库文件仍在，它照样占盘、照样可以清理。
    """

    model_config = ConfigDict(extra="forbid")

    symbol: str
    bytes: int
    in_watchlist: bool


class MarketStorageReport(BaseModel):
    """行情库容量读数：总量、所在卷剩余空间、低空间判断与逐库占用。

    三态纪律：
    - `free_bytes = None`：剩余空间**读不出来**（文件系统拒绝回答），不是 0；
    - `low_space = None`：同上前提下**不做判断**——不能把"不知道"读成"空间够"或"空间不足"。

    `total_bytes` 含 WAL/SHM 旁文件：写满磁盘的是全部文件；逐条覆盖卡上的 `file_bytes`
    仍只报主库，两者口径不同（前者回答"占了多少盘"，后者回答"下过没有"）。
    `low_space` 只是**警告**，不构成下载闸门——下载仍可开始。
    """

    model_config = ConfigDict(extra="forbid")

    total_bytes: int
    free_bytes: int | None
    threshold_bytes: int
    low_space: bool | None
    stores: list[MarketStoreEntry]


class MarketStoreDeleteResult(BaseModel):
    """一次行情库清理的答语：删掉了哪个交易对、释放了多少字节。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    reclaimed_bytes: int
