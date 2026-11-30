"""行情库跨层共享值类型：覆盖台账、窗口缺口与磁盘占用。

这些纯数据声明既被 `services/market_store/` 产出，也被 `services/infra/protocols.py`
作为抽象协议签名暴露给上层服务，放在 `models/` 以保持 `infra` 零出边。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

#: 一段缺口为什么缺：再问能补回来 / 上游最早一根之前 / 比自动补数追溯上限更早 /
#: 上游已核实该区间没有 K 线。
WindowGapReason = Literal["pending_fill", "beyond_upstream", "outside_auto_fill", "upstream_empty"]


@dataclass(frozen=True)
class CoverageRecord:
    """覆盖台账的一条：已确认的跨度，以及其中已知的空洞（都是 epoch ms，闭区间）。

    `holes` 是**本地 K 线缺失**的如实记录：写入两段不相邻的区间、实时流漏掉一根关盘 K 线、
    或页预算用完，都会在跨度中间留下洞。它不是"恒为空"的装饰字段。

    `earliest_known_epoch` 是上游的边界（这个周期在上游最早能取到哪一根），与 `covered_from`
    是两个问题：前者说"上游还有没有更旧的"，后者说"我们取到过哪里"。`None` 表示尚未探测过，
    不等于"上游没有更旧的"。

    `empty_spans` 是**上游已核实为空**的区间（epoch ms，闭区间）。它与 `holes` 分开：
    `holes` 说"本地没有"，`empty_spans` 说"上游也没有"。两者都保留，声明才能既如实报出本地
    缺失，又给出正确的理由；把空段并进 `holes` 销账会让本地缺失看起来从未存在。
    """

    timeframe: str
    covered_from: int | None
    covered_to: int | None
    holes: tuple[tuple[int, int], ...]
    updated_at: str
    earliest_known_epoch: int | None = None
    empty_spans: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class ShortfallReport:
    """一段请求窗口的完整性结论：够不够分析用。

    `unreachable_bars` 是缺口里上游物理上给不出的那部分（落在上游边界之外的根），
    `missing_bars - unreachable_bars` 等于还能去要的那部分（`actionable_missing_bars`）。
    上游边界未知（`earliest_known_epoch` 为 `None`）时它恒为 0。

    `available_bars` 是库里实得多少根（`requested_bars - missing_bars`），不随边界变。
    `covered` 是 `missing_bars == 0` 的等价表达（库里不缺）。
    `window_start` / `window_end` 是判定所依据的窗口本身（epoch ms，闭区间）。
    """

    requested_bars: int
    available_bars: int
    missing_bars: int
    covered: bool
    window_start: int = 0
    window_end: int = 0
    unreachable_bars: int = 0
    #: 缺口里"上游已核实为空"的根数；它是 `unreachable_bars` 的一部分，单列出来供设置页
    #: 说明"不是还能补的欠账"。
    upstream_empty_bars: int = 0

    @property
    def actionable_missing_bars(self) -> int:
        """缺口里还能去要的那部分（边界以内）。"""
        return max(0, self.missing_bars - self.unreachable_bars)


@dataclass(frozen=True)
class WindowGap:
    """读窗口里缺的一段（epoch ms，闭区间）与它为什么缺。"""

    start: int
    end: int
    reason: WindowGapReason


@dataclass(frozen=True)
class StoreFileUsage:
    """一个交易对行情库在本机实际占用的字节数（主库 + WAL/SHM 旁文件）。"""

    symbol: str
    bytes: int
