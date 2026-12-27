"""关盘 K 线异步落盘队列：写入失败时不得继续发布已收盘帧。"""

from __future__ import annotations

import threading
from collections.abc import Mapping

from prophex_gateway.services.market.stream_client_queue import KlinePersistenceQueue


def test_failed_closed_kline_write_skips_after_write_callback() -> None:
    attempted = threading.Event()
    after_write_calls: list[str] = []

    def failing_writer(symbol: str, timeframe: str, point: Mapping[str, object]) -> None:
        del symbol, timeframe, point
        attempted.set()
        raise RuntimeError("disk full")

    queue = KlinePersistenceQueue(failing_writer)
    queue.start()
    try:
        submitted = queue.submit(
            "BTCUSDT",
            "1h",
            {"close": "101"},
            after_write=lambda: after_write_calls.append("published"),
        )
        assert submitted is True
        assert attempted.wait(timeout=2.0)
    finally:
        queue.stop()
    assert after_write_calls == []
