"""快照新鲜度与流式 ticker 叠加（分析前的补拉行为）。"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from unittest import mock

from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.constants import CACHE_TTL, READINESS_SNAPSHOT_TTL_SECONDS
from prophex_gateway.services.market.market_service import MarketService


class _FakeBinanceClient:
    egress_fingerprint = "direct"

    def __init__(self, symbols: list[dict[str, Any]], tickers: dict[str, Any]) -> None:
        self._symbols = symbols
        self._tickers = tickers

    def get_usdtm_symbols(self) -> list[dict[str, Any]]:
        return self._symbols

    def get_ticker_24h(self) -> dict[str, Any]:
        return self._tickers


class _FlakyBinanceClient:
    """第一次 429（错误盖章 `stamped_egress`），之后成功；`egress_fingerprint` 是当前出口。

    两件事必须分得开：错误发生时实际使用的出口（随错误记账），与当前生效的出口
    （退避判据拿它核对）——出口在请求飞行中切换时两者可以不同。
    """

    egress_fingerprint = "direct"

    def __init__(self, *, stamped_egress: str = "direct") -> None:
        self.calls = 0
        self._stamped_egress = stamped_egress

    def get_usdtm_symbols(self) -> list[dict[str, Any]]:
        self.calls += 1
        if self.calls == 1:
            raise BinanceClientError(
                "http_429", retry_after_seconds=60, egress_fingerprint=self._stamped_egress
            )
        return [{"symbol": "BTCUSDT"}]

    def get_ticker_24h(self) -> dict[str, Any]:
        return {"BTCUSDT": {"price": "100", "change_pct": "1"}}


def test_reconnect_keeps_the_backoff_while_the_egress_is_unchanged() -> None:
    """同一出口仍被限流时，重连只是再撞一次墙——照实返回等待时间，不假装恢复。"""
    binance = _FlakyBinanceClient()
    service = MarketService(
        task_service=cast(Any, object()), binance_client=cast(BinanceClient, binance)
    )

    failed = service.refresh_readiness(force=True)
    assert failed.status == "fail"
    assert binance.calls == 1

    blocked = service.reconnect()
    assert binance.calls == 1, "退避生效期间不得再打上游"
    assert blocked.status == "fail"
    assert service.refresh_backoff_retry_after() is not None


def test_a_backoff_does_not_carry_over_to_a_changed_egress() -> None:
    """冷却记在错误自带的出口上：出口换了就自动失效——"后开代理"的自愈不经过任何重连调用。"""
    binance = _FlakyBinanceClient()
    service = MarketService(
        task_service=cast(Any, object()), binance_client=cast(BinanceClient, binance)
    )

    failed = service.refresh_readiness(force=True)
    assert failed.status == "fail"
    assert service.refresh_backoff_retry_after() is not None

    binance.egress_fingerprint = "127.0.0.1:7890"
    assert service.refresh_backoff_retry_after() is None, "旧出口的等待时间对新出口不成立"
    recovered = service.refresh_readiness(force=True)
    assert binance.calls == 2, "换出口后不经重连也要真的重新取证"
    assert recovered.data_source == "live"


def test_a_backoff_skipped_evaluation_does_not_freshen_the_evidence_time() -> None:
    """退避跳过 ⇒ 没碰过上游 ⇒ `checked_at` 沿用上一次证据，不冒充"刚探测"。"""
    binance = _FlakyBinanceClient()
    service = MarketService(
        task_service=cast(Any, object()), binance_client=cast(BinanceClient, binance)
    )

    failed = service.refresh_readiness(force=True)
    first_evidence = failed.checked_at
    assert first_evidence is not None

    blocked = service.refresh_readiness(force=True)
    assert binance.calls == 1, "退避生效期间不得再打上游"
    assert blocked.checked_at == first_evidence, (
        "这次评估没有新的上游证据：checked_at 必须还是上一次取证的时刻"
    )


def test_streamed_ticker_overlays_rest_snapshot_without_losing_analysis_fields() -> None:
    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    binance = _FakeBinanceClient(
        symbols=[{"symbol": "BTCUSDT"}],
        tickers={
            "BTCUSDT": {
                "price": "99",
                "change_pct": "-1",
                "quote_volume": "123",
                "trade_count": "456",
            }
        },
    )
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))
    service.refresh_readiness(force=True)
    service.apply_stream_ticker("BTCUSDT", price="100", change_pct="1.5")

    assert service.live_symbol_ticker("BTCUSDT") == {
        "price": "100",
        "change_pct": "1.5",
        "quote_volume": "123",
        "trade_count": "456",
    }


def test_ticker_times_separate_the_streamed_price_from_the_24h_snapshot() -> None:
    """chat 要说清“这个价是哪一刻的”，价格与 24h 统计可能不是同一时刻。"""

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    binance = _FakeBinanceClient(
        symbols=[{"symbol": "BTCUSDT"}],
        tickers={
            "BTCUSDT": {
                "price": "99",
                "change_pct": "-1",
                "quote_volume": "1",
                "trade_count": "2",
            }
        },
    )
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))

    with mock.patch(
        "prophex_gateway.services.market.market_symbol_service.time.monotonic"
    ) as mock_time:
        mock_time.return_value = 1000.0
        service.refresh_readiness(force=True)
        rest_price_at, rest_snapshot_at = service.live_symbol_ticker_times("BTCUSDT")
        assert rest_price_at == rest_snapshot_at, "没有流时价格与 24h 统计同属一份快照"

        service.apply_stream_ticker("BTCUSDT", price="100", change_pct="1")
        price_at, snapshot_at = service.live_symbol_ticker_times("BTCUSDT")
        assert snapshot_at == rest_snapshot_at, "24h 统计仍来自 REST 快照"
        assert price_at is not None and rest_price_at is not None and price_at >= rest_price_at

        mock_time.return_value = 1000.0 + CACHE_TTL + 1
        stale_price_at, stale_snapshot_at = service.live_symbol_ticker_times("BTCUSDT")
        assert (stale_price_at, stale_snapshot_at) == (rest_snapshot_at, rest_snapshot_at), (
            "流过期后价格时刻回落到 REST 时刻，不把旧推送说成新"
        )


def test_fresh_streamed_ticker_keeps_rest_snapshot_live_between_refreshes() -> None:
    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    binance = _FakeBinanceClient(
        symbols=[{"symbol": "BTCUSDT"}],
        tickers={"BTCUSDT": {"price": "99", "change_pct": "-1"}},
    )
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))

    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as mock_time:
        mock_time.return_value = 1000.0
        service.refresh_readiness(force=True)
        # Cache is now CACHE_TTL + 1 seconds old → stale.
        mock_time.return_value = 1000.0 + CACHE_TTL + 1

        assert service.current_live_source() == "cached"
        service.apply_stream_ticker("BTCUSDT", price="100", change_pct="1.5")

        assert service.current_live_source() == "live"
        assert service.readiness_detail("live") == "fresh live stream ticker"


def test_the_snapshot_container_never_ages_the_snapshot_out_on_its_own() -> None:
    """快照的新旧只有一个判据（`_cache_expired` 读 `_cache_ts`），容器不许自己再决定一次。

    回归护栏：那格存放处的 ttl 若被写成有限值，`has_live_cache` 会抢在判据之前答"没有缓存"，
    于是"上游很久没刷新了"（`cached`，真实）被读成"上游一次都没答过话"（`unavailable`，假）。
    """

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    binance = _FakeBinanceClient(
        symbols=[{"symbol": "BTCUSDT"}],
        tickers={"BTCUSDT": {"price": "99", "change_pct": "-1"}},
    )
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))

    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as mock_time:
        mock_time.return_value = 1000.0
        service.refresh_readiness(force=True)
        # 一年后：判据说它过期了，容器自己一句话都不能说
        mock_time.return_value = 1000.0 + 365 * 24 * 60 * 60

        assert service.has_live_cache(), "容器把快照提前删掉了：同一次过期有了两份真源"
        assert service.current_live_source() == "cached"


def test_stale_snapshot_keeps_watchlist_available_when_refresh_fails() -> None:
    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    class UnavailableAfterWarmupBinance(_FakeBinanceClient):
        def __init__(self) -> None:
            super().__init__(
                symbols=[{"symbol": "BTCUSDT"}],
                tickers={"BTCUSDT": {"price": "99", "change_pct": "-1"}},
            )
            self.unavailable = False

        def get_usdtm_symbols(self) -> list[dict[str, Any]]:
            if self.unavailable:
                raise BinanceClientError("network_error")
            return super().get_usdtm_symbols()

    binance = UnavailableAfterWarmupBinance()
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))
    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as mock_time:
        mock_time.return_value = 1000.0
        service.refresh_readiness(force=True)
        binance.unavailable = True
        mock_time.return_value = 1000.0 + CACHE_TTL + 1
        readiness = service.refresh_readiness()
        items = service.resolve_symbols(["BTCUSDT"])

    assert readiness.status == "attention"
    assert readiness.data_source == "cached"
    assert items["BTCUSDT"].data_source == "cached"
    assert items["BTCUSDT"].status_code is not None
    assert items["BTCUSDT"].status_code.value == "market_cached"


def test_stale_streamed_ticker_does_not_override_a_fresh_rest_snapshot_for_that_symbol() -> None:
    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    binance = _FakeBinanceClient(
        symbols=[{"symbol": "BTCUSDT"}, {"symbol": "ETHUSDT"}],
        tickers={
            "BTCUSDT": {"price": "99", "change_pct": "-1"},
            "ETHUSDT": {"price": "199", "change_pct": "-2"},
        },
    )
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))

    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as mock_time:
        mock_time.return_value = 1000.0
        service.refresh_readiness(force=True)
        # BTCUSDT stream ticker will become stale after time advances.
        service.apply_stream_ticker("BTCUSDT", price="100", change_pct="1")
        # Advance past CACHE_TTL: BTCUSDT is stale, ETHUSDT is fresh.
        mock_time.return_value = 1000.0 + CACHE_TTL + 1
        service.apply_stream_ticker("ETHUSDT", price="200", change_pct="2")

        assert service.current_live_source() == "live"
        assert service.live_symbol_ticker("BTCUSDT") == {"price": "99", "change_pct": "-1"}
        assert service.live_symbol_ticker("ETHUSDT") == {"price": "200", "change_pct": "2"}


def test_analysis_refreshes_a_stale_snapshot_even_while_the_stream_is_fresh() -> None:
    """分析输入必须拿到不过期的 24h 量能/成交笔数。

    流新鲜会把行情源判为 "live"（有意的设计，见上一条用例），代价是
    `_refresh_binance_cache` 不再被触发，quote_volume_24h / trade_count_24h 会
    停在启动那一刻。这两个字段只存在于 REST 快照里，且会直接进入 LLM 提示词与
    量能评估，所以分析前必须按真实年龄补拉一次。
    """

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    class CountingBinance(_FakeBinanceClient):
        def __init__(self) -> None:
            super().__init__(
                symbols=[{"symbol": "BTCUSDT"}],
                tickers={
                    "BTCUSDT": {
                        "price": "99",
                        "change_pct": "-1",
                        "quote_volume": "100",
                        "trade_count": "10",
                    }
                },
            )
            self.ticker_calls = 0

        def get_ticker_24h(self) -> dict[str, Any]:
            self.ticker_calls += 1
            return self._tickers

    binance = CountingBinance()
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))
    service.refresh_readiness(force=True)
    assert binance.ticker_calls == 1

    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as mock_time:
        mock_time.return_value = 1000.0
        service.refresh_readiness(force=True)
        calls_after_refresh = binance.ticker_calls

        # 时钟推进到快照过期之后，并在该时刻补推一次流（模拟应用长开、流持续推送）：
        # 流新鲜 ⇒ 行情源仍判为 live，常规路径不会再刷新快照。
        mock_time.return_value = 1000.0 + CACHE_TTL + 1
        service.apply_stream_ticker("BTCUSDT", price="100", change_pct="1.5")
        assert service.current_live_source() == "live"

        service.ensure_snapshot_fresh()

    assert binance.ticker_calls == calls_after_refresh + 1, "陈旧快照应在分析前被补拉"


def test_analysis_does_not_refresh_a_fresh_snapshot() -> None:
    """反向约束：快照还新鲜时不该多打一次 REST。"""

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    class CountingBinance(_FakeBinanceClient):
        def __init__(self) -> None:
            super().__init__(symbols=[{"symbol": "BTCUSDT"}], tickers={"BTCUSDT": {"price": "99"}})
            self.ticker_calls = 0

        def get_ticker_24h(self) -> dict[str, Any]:
            self.ticker_calls += 1
            return self._tickers

    binance = CountingBinance()
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))
    service.refresh_readiness(force=True)
    calls_after_refresh = binance.ticker_calls

    service.ensure_snapshot_fresh()

    assert binance.ticker_calls == calls_after_refresh


def test_readiness_check_without_a_remembered_snapshot_actually_probes() -> None:
    """没有记忆快照时必须先取证，不能凭一个空缓存就下 unavailable 结论。

    回归护栏：此前的 else 分支只读 `current_live_source`，而它依赖已被填充的缓存。
    心跳轮询里诊断请求与自选列表请求是并发的，诊断先到就会看到空缓存，
    于是"还没查过"被当成"不可用"——而左栏稍后拿到价格，两个界面就自相矛盾了。
    """

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    binance = _FakeBinanceClient(
        symbols=[{"symbol": "BTCUSDT"}],
        tickers={"BTCUSDT": {"price": "99", "change_pct": "-1"}},
    )
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))

    check = service.build_readiness_check(force_refresh=False)

    assert check.status == "ok", "首次询问就应真实取证，而不是把空缓存报成不可用"
    assert check.detail.startswith("fresh live")


def test_expired_readiness_snapshot_is_not_reused_as_current_state() -> None:
    """启动时的 fail 结论不得被无限期当成现状。

    回归护栏：`build_readiness_check(force_refresh=False)` 曾无条件复用记忆快照，
    而心跳轮询正是走这条非强制路径；启动探针只跑一次、之后没有任何周期性刷新，
    于是上游恢复后诊断仍报 fail，前端就一直挂着"行情暂不可用"。
    """

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    class FlakyBinance(_FakeBinanceClient):
        def __init__(self) -> None:
            super().__init__(
                symbols=[{"symbol": "BTCUSDT"}],
                tickers={"BTCUSDT": {"price": "99", "change_pct": "-1"}},
            )
            self.healthy = False

        def get_usdtm_symbols(self) -> list[dict[str, Any]]:
            if not self.healthy:
                raise BinanceClientError("network_error")
            return super().get_usdtm_symbols()

        def get_ticker_24h(self) -> dict[str, Any]:
            if not self.healthy:
                raise BinanceClientError("network_error")
            return super().get_ticker_24h()

    binance = FlakyBinance()
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))
    with mock.patch("prophex_gateway.services.market.market_service.time.monotonic") as mock_time:
        mock_time.return_value = 1000.0
        # 启动时上游不可达 → 记下一份 fail 快照
        assert service.refresh_readiness(force=True).status == "fail"

        # 上游恢复；快照仍新鲜时允许复用，不额外打 Binance
        binance.healthy = True
        assert service.build_readiness_check(force_refresh=False).status == "fail"

        # 该快照过期（心跳在 TTL 之后再次询问）
        stale = service._readiness_snapshot
        assert stale is not None
        service._readiness_snapshot = replace(
            stale,
            checked_at=datetime.now(timezone.utc)
            - timedelta(seconds=READINESS_SNAPSHOT_TTL_SECONDS + 1),
        )
        mock_time.return_value = 1000.0 + READINESS_SNAPSHOT_TTL_SECONDS + 20

        check = service.build_readiness_check(force_refresh=False)

    assert check.status == "ok", "过期的记忆结论不得冒充当前状态"
    assert check.checked_at is not None


def test_a_rate_limit_recorded_for_the_failing_egress_does_not_block_a_new_one() -> None:
    """冷却记在**错误发生时实际使用的出口**上：错误说旧出口、当前已是新出口 ⇒ 不拦。

    出口在请求飞行中切换时（先开项目、后开 Clash），旧出口的失败不能被记到新出口
    头上——否则"出口变了冷却即失效"的自愈判据被自己的记账破坏，显式重连全部被吞。
    """
    binance = _FlakyBinanceClient(stamped_egress="direct")
    binance.egress_fingerprint = "127.0.0.1:7890"
    service = MarketService(
        task_service=cast(Any, object()), binance_client=cast(BinanceClient, binance)
    )

    failed = service.refresh_readiness(force=True)
    assert failed.status == "fail"
    assert binance.calls == 1

    retried = service.reconnect()
    assert binance.calls == 2, "失败记在旧出口（direct）上，新出口（代理）不被拦"
    assert retried.data_source == "live"
    assert service.refresh_backoff_retry_after() is None


def test_a_transient_failure_records_no_cooldown() -> None:
    """瞬时失败（超时/网络错误）不记账：自动路径有节拍，显式重连不该被冷却吞掉。"""

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    class UnreachableBinance(_FakeBinanceClient):
        def __init__(self) -> None:
            super().__init__(symbols=[], tickers={})
            self.calls = 0

        def get_usdtm_symbols(self) -> list[dict[str, Any]]:
            self.calls += 1
            raise BinanceClientError("network_error")

    binance = UnreachableBinance()
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))

    assert service.refresh_readiness(force=True).status == "fail"
    assert service.refresh_backoff_retry_after() is None, "瞬时失败没有冷却账本"

    assert service.reconnect().status == "fail"
    assert binance.calls == 2, "显式重连立即重新取证，不被冷却拦下"


def test_concurrent_refreshes_share_one_upstream_attempt() -> None:
    """单飞：并发赶到取证点的调用共享同一次在途尝试——N 个并发恰好一次上游请求。

    从前慢锁让后来者排队各查各的：心跳与显式重连撞在一起时，第二次取证要在
    第一次的级联超时之后再叠一遍。
    """

    class Tasks:
        def get_symbol_status(self, symbol: str) -> str:
            return "idle"

    class GatedBinance(_FakeBinanceClient):
        def __init__(self) -> None:
            super().__init__(symbols=[{"symbol": "BTCUSDT"}], tickers={"BTCUSDT": {"price": "99"}})
            self.started = threading.Event()
            self.release = threading.Event()
            self.calls = 0

        def get_usdtm_symbols(self) -> list[dict[str, Any]]:
            self.calls += 1
            self.started.set()
            assert self.release.wait(timeout=5)
            return super().get_usdtm_symbols()

    binance = GatedBinance()
    service = MarketService(task_service=Tasks(), binance_client=cast(BinanceClient, binance))

    with ThreadPoolExecutor(max_workers=3) as pool:
        leader = pool.submit(service.refresh_readiness, force=True)
        assert binance.started.wait(timeout=5)
        followers = [pool.submit(service.refresh_readiness, force=True) for _ in range(2)]
        binance.release.set()
        leader_result = leader.result(timeout=5)
        follower_results = [item.result(timeout=5) for item in followers]

    assert binance.calls == 1, "并发的取证必须共享同一次上游尝试"
    assert leader_result.status == "ok"
    assert [item.status for item in follower_results] == ["ok", "ok"]
