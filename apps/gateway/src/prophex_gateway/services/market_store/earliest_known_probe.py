"""上游最早可得 K 线边界的探测与落账。"""

from __future__ import annotations

from datetime import UTC, datetime

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.time_utils import iso_to_epoch_ms
from prophex_gateway.services.market_store.coverage_facts import CoverageFacts
from prophex_gateway.services.market_store.store_support import KlinesProvider

__all__ = ["EarliestKnownProbe"]


class EarliestKnownProbe:
    """向上游询问某周期最早一根并把答案只往更早写进台账。"""

    def __init__(
        self,
        *,
        coverage_facts: CoverageFacts,
        klines_provider: KlinesProvider,
        log_service: LogService | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._coverage_facts = coverage_facts
        self._klines_provider = klines_provider
        self._log_service = log_service
        self._clock = clock

    def ask(
        self, symbol: str, timeframe: str, *, raise_on_access_block: bool = False
    ) -> int | None:
        """问一次上游并把答案落账（只往更早写）；问不出来返回 `None`，一个字都不写。"""
        try:
            rows = self._klines_provider.get_klines(
                symbol,
                interval=timeframe,
                limit=1,
                # epoch 0 就是"最早"：上游会从它能给的第一根开始返回。用 fromtimestamp(0)
                # 而不是 datetime(1970, 1, 1)：后者要写 tzinfo=，少一个字母就是 UTC 变本地时区。
                start_time=datetime.fromtimestamp(0, tz=UTC),
            )
        except Exception as exc:
            if self._log_service is not None:
                self._log_service.debug(
                    "gateway.market_store",
                    f"earliest-known probe failed timeframe={timeframe}: {exc}",
                    symbol=symbol,
                )
            reason = str(exc).strip().lower()
            if raise_on_access_block and (
                reason.startswith("http_451") or reason.startswith("http_403")
            ):
                raise ValueError(str(exc)) from exc
            return None
        if not rows:
            return None
        epoch_ms = iso_to_epoch_ms(str(rows[0]["ts"]))
        self._coverage_facts.record_earliest_known(
            symbol, timeframe, epoch_ms, self._clock.now_iso()
        )
        return epoch_ms
