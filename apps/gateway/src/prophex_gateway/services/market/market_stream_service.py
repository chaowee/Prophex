from __future__ import annotations

import json
import logging
import queue
import threading
import time
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Callable, Literal

from prophex_gateway.models.system import StreamDelivery
from prophex_gateway.models.tasks import ANALYSIS_TIMEFRAMES
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import ProxyRuntime, redact_proxy_credentials
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_stream_frames import (
    iso_utc_now,
    normalize_stream_symbol,
    parse_kline_frame,
    parse_ticker_frame,
)
from prophex_gateway.services.market.market_stream_protocol import (
    UpstreamControlError,
    parse_control_error,
    stream_diff,
    subscribed_families,
)
from prophex_gateway.services.market.stream_client_queue import (
    KlinePersistenceQueue,
    StreamClientQueue,
    StreamEvent,
)
from prophex_gateway.services.market.stream_health import (
    STREAM_SILENCE_THRESHOLD_SECONDS,
    build_stream_delivery,
    is_upstream_silent,
)

StreamStatus = Literal["connecting", "connected", "reconnecting", "disconnected"]
WebSocketFactory = Callable[[str], object]
MAX_STREAM_WATCHLIST_SYMBOLS = 50

#: `recv` 的节拍，也是订阅差分生效的周期上界（0.2 秒兼顾低延迟与低空转开销）。
RECEIVE_TICK_SECONDS = 0.2

#: 两条控制消息之间的最小间隔：上游限制 JSON 控制帧 ≤5 条/秒，0.5 秒将单次差分（最多 2 条）压在 4 条/秒内。
CONTROL_MIN_INTERVAL_SECONDS = 0.5

#: 上游拒绝控制消息后的全局控制节流退避（秒）。
CONTROL_REJECT_BACKOFF_SECONDS = 5.0

InternalStreamsProvider = Callable[[], tuple[frozenset[str], frozenset[tuple[str, str]]]]


class MarketStreamService:
    """单条上游 WebSocket 承载本地所有浏览器订阅并按差分动态增减流。"""

    def __init__(
        self,
        market_service: MarketService,
        *,
        stream_url: str,
        log_service: LogService | None = None,
        connection_factory: WebSocketFactory | None = None,
        proxy_runtime: ProxyRuntime | None = None,
        max_clients: int = 64,
    ) -> None:
        self._market_service = market_service
        self._stream_url = stream_url.rstrip("/")
        self._log_service = log_service
        self._connection_factory = connection_factory
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._max_clients = max_clients
        self._subscriptions: dict[str, tuple[str | None, str, frozenset[str]]] = {}
        self._queues: dict[str, StreamClientQueue] = {}
        self._latest_tickers: dict[str, StreamEvent] = {}
        self._latest_klines: dict[tuple[str, str], StreamEvent] = {}
        self._last_closed_klines: dict[tuple[str, str], StreamEvent] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._reconnect_requested = threading.Event()
        self._connected_at: float | None = None
        self._connect_generation = 0
        self._changed = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_connection: object | None = None
        self._applied_streams: frozenset[str] = frozenset()
        self._rejected_streams: set[str] = set()
        self._last_control_at = 0.0
        self._control_request_id = 0
        self._pending_controls: dict[int, tuple[str, tuple[str, ...]]] = {}
        self._control_retry_after = 0.0
        # 最后一次收到上游帧的时刻（UTC；`None` = 这条进程还没收到过）。`_run` 那个线程写、
        # 请求线程读，读到的是一整个 datetime 引用，不需要锁。它只回答"这条链路还送不送帧"，
        # 不回答"这一帧有没有用"——被订阅过滤丢掉的帧也算到过（见 `delivery_report`）。
        self._last_frame_at: datetime | None = None
        self._last_family_frame_at: dict[str, datetime] = {}
        self._last_family_monotonic: dict[str, float] = {}
        self._family_subscribed_at: dict[str, float] = {}
        self._family_subscribed_utc: dict[str, datetime] = {}
        self._status: StreamStatus = "disconnected"
        self._internal_streams_provider: InternalStreamsProvider | None = None
        self._frame_listener: Callable[[StreamEvent], None] | None = None
        self._kline_persister = KlinePersistenceQueue(
            lambda sym, tf, pt: self._market_service.apply_stream_kline(sym, tf, pt, True)
        )

    def set_internal_streams_provider(self, provider: InternalStreamsProvider | None) -> None:
        """注册内部后台消费者（如本机触价提醒监控）所需的最小订阅集合。"""
        with self._lock:
            self._internal_streams_provider = provider
        self._changed.set()

    def notify_internal_subscriptions_changed(self) -> None:
        """通知接收循环按最新内部订阅重算上游差分。"""
        with self._lock:
            self._prune_latest_events_locked()
            self._rejected_streams &= frozenset(self.build_streams())
        self._changed.set()

    def set_frame_listener(self, listener: Callable[[StreamEvent], None] | None) -> None:
        """注册实时行情帧旁路监听器（在行情缓存更新后调用）。"""
        self._frame_listener = listener

    def broadcast_event(self, event: StreamEvent) -> None:
        """向当前所有已打开的本地 WebSocket 客户端广播事件（如触价提醒触发）。"""
        self._publish(event)

    def start(self) -> None:
        self._kline_persister.start()
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="prophex-market-stream", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._changed.set()
        self._close_active_connection()
        if self._thread is not None:
            self._thread.join(timeout=3)
        self._thread = None
        self._kline_persister.stop()
        self._set_status("disconnected")
        with self._lock:
            self._subscriptions.clear()
            self._queues.clear()
            self._latest_tickers.clear()
            self._latest_klines.clear()
            self._last_closed_klines.clear()
            self._rejected_streams.clear()
            self._last_frame_at = None
            self._last_family_frame_at.clear()
            self._last_family_monotonic.clear()
            self._family_subscribed_at.clear()
            self._family_subscribed_utc.clear()

    def request_reconnect(self) -> None:
        """让当前上游连接立刻退场；`_run` 用当前代理计划重新建连。"""
        if self._thread is None or not self._thread.is_alive():
            self.start()
            return
        self._reconnect_requested.set()
        self._set_status("reconnecting")
        self._changed.set()
        self._close_active_connection()

    def open_client(self) -> tuple[str, StreamClientQueue]:
        client_id = uuid.uuid4().hex
        client_queue = StreamClientQueue(maxsize=256)
        with self._lock:
            if len(self._queues) >= self._max_clients:
                raise ConnectionError("max stream clients reached")
            self._queues[client_id] = client_queue
            self._enqueue(client_queue, self._connection_event(self._status))
        return client_id, client_queue

    def close_client(self, client_id: str) -> None:
        """移除客户端订阅，由接收循环在下一拍按差分退订或空闲收尾。"""
        with self._lock:
            self._queues.pop(client_id, None)
            if self._subscriptions.pop(client_id, None) is not None:
                self._prune_latest_events_locked()
                self._rejected_streams &= frozenset(self.build_streams())
                self._changed.set()

    def subscribe(
        self, client_id: str, *, symbol: str | None, timeframe: str, watchlist_symbols: list[str]
    ) -> None:
        """更新客户端订阅并回发快照；图表标的与周期未变时保留队列内尚未消费的该图 K 线帧。"""
        if timeframe not in ANALYSIS_TIMEFRAMES:
            return
        normalized_symbol = self._normalize_symbol(symbol) if symbol else None
        normalized_watchlist = frozenset(
            normalized
            for item in watchlist_symbols[:MAX_STREAM_WATCHLIST_SYMBOLS]
            if (normalized := self._normalize_symbol(item))
        )
        with self._lock:
            if client_id not in self._queues:
                return
            previous = self._subscriptions.get(client_id)
            current = (normalized_symbol, timeframe, normalized_watchlist)
            if previous == current:
                return
            self._subscriptions[client_id] = current
            self._prune_latest_events_locked()
            self._rejected_streams &= frozenset(self.build_streams())
            client_queue = self._queues[client_id]
            same_chart = (
                previous is not None
                and normalized_symbol is not None
                and (previous[0], previous[1]) == (normalized_symbol, timeframe)
            )
            if same_chart:
                client_queue.retain_matching(
                    lambda ev: (
                        self._client_accepts_event_locked(client_id, ev)
                        and ev.get("type") != "snapshot"
                    )
                )
            else:
                self._drain_queue(client_queue)
            self._enqueue(client_queue, self._snapshot_event_locked(client_id))
        self._changed.set()

    def get_event(
        self, client_queue: StreamClientQueue, timeout: float = 1.0
    ) -> StreamEvent | None:
        try:
            return client_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def delivery_report(self, language: str = "zh-CN") -> StreamDelivery:
        """上游那条流此刻在不在送帧：运行时状态与系统诊断共用这一处判据。"""
        return build_stream_delivery(
            streams=self.build_streams(),
            last_frame_at=self._last_frame_at,
            family_frame_at=self._last_family_frame_at,
            family_subscribed_at=self._family_subscribed_utc,
            language=language,
        )

    def _run(self) -> None:
        retry_seconds = 1.0
        while not self._stop.is_set():
            streams = self.build_streams()
            if not streams:
                self._set_status("disconnected")
                self._changed.wait(1.0)
                self._changed.clear()
                continue
            self._set_status("connecting" if retry_seconds == 1.0 else "reconnecting")
            try:
                connection = self._connect(streams)
                self._active_connection = connection
                # 连接 URL 里带的这批就是这条连接此刻的订阅集合，差分以它为起点；
                # 控制面节流/退避/待回复表都属于**旧连接**，新连接从干净状态开始。
                self._applied_streams = frozenset(streams)
                with self._lock:
                    self._rejected_streams.clear()
                self._last_control_at = 0.0
                self._control_retry_after = 0.0
                self._pending_controls.clear()
                self._connected_at = time.monotonic()
                connected_utc = datetime.now(timezone.utc)
                self._connect_generation = self._proxy_runtime.generation
                self._last_frame_at = None
                self._last_family_frame_at = {}
                self._last_family_monotonic = {}
                self._family_subscribed_at = {
                    family: self._connected_at
                    for family in subscribed_families(self._applied_streams)
                }
                self._family_subscribed_utc = {
                    family: connected_utc for family in subscribed_families(self._applied_streams)
                }
                self._reconnect_requested.clear()
                self._set_status("connected")
                retry_seconds = 1.0
                self._receive_loop(connection)
            except (
                Exception
            ) as exc:  # upstream failures are intentionally converted into status events
                if not self._stop.is_set() and self._log_service is not None:
                    self._log_service.warning(
                        "gateway.market_stream",
                        f"Binance stream disconnected: {redact_proxy_credentials(str(exc))}",
                    )
            finally:
                self._active_connection = None
                self._connected_at = None
                self._family_subscribed_utc.clear()
                self._close_connection(connection if "connection" in locals() else None)
            if self._stop.is_set():
                break
            if not self.build_streams():
                # 订阅被清空而收工（`_receive_loop` 因期望集合为空返回）：关掉连接，回"没有流"的等待。
                # 这里刻意**不报** `reconnecting`——实情是"暂时没人要看"，报重连会让徽章闪一下，
                # 而紧接着的下一拍又会把它改成 `disconnected`。也不长退避：这不是上游的错。
                self._set_status("disconnected")
                continue
            if self._reconnect_requested.is_set():
                # 用户显式重连：不是故障恢复，别让上一轮的错误退避拖慢它。
                self._reconnect_requested.clear()
                retry_seconds = 1.0
            self._set_status("reconnecting")
            # **先清再等**：`_changed` 现在只服务"空闲时来了新订阅"那件事，而一次连接期间发生过的
            # 订阅会把它一直置着——不清的话，出错重连时那次退避会被白跳一次（`wait` 立刻返回）。
            # 清在**等之前**而不是之后：退避期间真来的唤醒仍然算数（它说明订阅变了，值得立刻重连）。
            self._changed.clear()
            self._changed.wait(retry_seconds)
            retry_seconds = min(retry_seconds * 2, 15.0)

    def _connect(self, streams: list[str]) -> object:
        url = f"{self._stream_url}/stream?streams={'/'.join(streams)}"
        if self._connection_factory is not None:
            return self._connection_factory(url)
        from websockets.sync.client import connect

        # `websockets` 不像 httpx 那样在构造时冻结代理，但让它自己读 env 会绕过
        # `ProxyRuntime` 的统一解析：显式传计划里的 URL（直连时传 None）。
        return connect(
            url,
            proxy=self._proxy_runtime.websocket_proxy(),
            open_timeout=10,
            close_timeout=2,
        )

    def _receive_loop(self, connection: object) -> None:
        """收上游帧，并在每一拍把订阅差分落回这条连接上。

        退出条件只有两个：`_stop`（停机）与"期望集合空了"（没人订了）。**订阅变更不再是退出条件**，
        它变成了这一拍要发出去的一条消息。

        每收到一帧也要算一次差分：行情活跃时 `recv` 从不超时，只靠超时那一拍会让差分永远发不出去
        （自选 50 条 ticker 就足以做到这件事）。
        """
        recv = getattr(connection, "recv", None)
        if not callable(recv):
            raise RuntimeError("stream_connection_missing_recv")
        while not self._stop.is_set():
            if self._proxy_runtime.generation != self._connect_generation:
                # 用户重连后代理计划换了一代：旧 socket 仍绑在旧出口上，自己退场。
                if self._log_service is not None:
                    self._log_service.info(
                        "gateway.market_stream",
                        "Proxy settings changed; reconnecting upstream stream",
                    )
                return
            try:
                raw = recv(timeout=RECEIVE_TICK_SECONDS)
            except TimeoutError:
                if self._stream_is_silent():
                    if self._log_service is not None:
                        self._log_service.warning(
                            "gateway.market_stream",
                            "Upstream stream silent for over "
                            f"{int(STREAM_SILENCE_THRESHOLD_SECONDS)}s; reconnecting",
                        )
                    return
                if not self._apply_subscription_changes(connection):
                    return
                continue
            if raw is not None:
                self._last_frame_at = datetime.now(timezone.utc)
                self.handle_raw_event(raw)
            if self._stream_is_silent():
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.market_stream",
                        "Upstream stream family silent for over "
                        f"{int(STREAM_SILENCE_THRESHOLD_SECONDS)}s; reconnecting",
                    )
                return
            if not self._apply_subscription_changes(connection):
                return

    def _stream_is_silent(self) -> bool:
        """按已订阅流族检查连接静默；同连接 `ticker` 活跃时放宽低流动性 `kline` 的静默上限。"""
        now_mono = time.monotonic()
        last_age = (
            (datetime.now(timezone.utc) - self._last_frame_at).total_seconds()
            if self._last_frame_at is not None
            else None
        )
        return is_upstream_silent(
            applied_streams=self._applied_streams,
            last_family_monotonic=self._last_family_monotonic,
            family_subscribed_at=self._family_subscribed_at,
            connected_at=self._connected_at,
            last_frame_age_seconds=last_age,
            now_monotonic=now_mono,
        )

    def _apply_subscription_changes(self, connection: object) -> bool:
        """把期望的 stream 集合按差分落到当前连接；无客户端订阅时返回 False 收工。"""
        raw_desired = frozenset(self.build_streams())
        if not raw_desired:
            with self._lock:
                self._rejected_streams.clear()
            return False
        with self._lock:
            self._rejected_streams &= raw_desired
            desired = raw_desired - frozenset(self._rejected_streams)
        if not desired and not self._applied_streams:
            return True
        if desired == self._applied_streams:
            return True
        if time.monotonic() - self._last_control_at < CONTROL_MIN_INTERVAL_SECONDS:
            return True
        if time.monotonic() < self._control_retry_after:
            return True
        sender = getattr(connection, "send", None)
        if not callable(sender):
            raise RuntimeError("stream_connection_missing_send")
        previous_families = subscribed_families(self._applied_streams)
        to_subscribe, to_unsubscribe = stream_diff(self._applied_streams, desired)
        if to_subscribe:
            self._send_control(sender, "SUBSCRIBE", to_subscribe)
        if to_unsubscribe:
            self._send_control(sender, "UNSUBSCRIBE", to_unsubscribe)
        # 记在**发送之后**：`send` 抛错时这条不该被记成已应用（重连后会按新集合重新对齐）。
        self._applied_streams = desired
        now_mono = time.monotonic()
        now_utc = datetime.now(timezone.utc)
        self._last_control_at = now_mono
        active_families = subscribed_families(desired)
        for family in active_families - previous_families:
            self._family_subscribed_at[family] = now_mono
            self._family_subscribed_utc[family] = now_utc
        for stale_family in previous_families - active_families:
            self._family_subscribed_at.pop(stale_family, None)
            self._family_subscribed_utc.pop(stale_family, None)
            self._last_family_monotonic.pop(stale_family, None)
            self._last_family_frame_at.pop(stale_family, None)
        if self._log_service is not None:
            self._log_service.info(
                "gateway.market_stream",
                f"Upstream subscription updated added={len(to_subscribe)}"
                f" removed={len(to_unsubscribe)} total={len(desired)}",
            )
        return True

    def _send_control(
        self, sender: Callable[[str], object], method: str, streams: tuple[str, ...]
    ) -> None:
        """发一条控制消息。`id` 是上游要求的无符号整数——它只用于把回复对回来（拒绝时日志里认得出是哪次）。"""
        self._control_request_id += 1
        request_id = self._control_request_id
        # 记下"这一条发的是哪几条流"：拒绝帧只带 `id`。
        self._pending_controls[request_id] = (method, streams)
        while len(self._pending_controls) > 16:
            self._pending_controls.pop(next(iter(self._pending_controls)))
        sender(json.dumps({"method": method, "params": list(streams), "id": request_id}))

    def handle_raw_event(self, raw: object) -> None:
        if not isinstance(raw, str):
            return
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(payload, Mapping):
            return
        data = payload.get("data", payload)
        if not isinstance(data, Mapping):
            return
        event_type = data.get("e")
        if event_type == "24hrTicker":
            self._last_family_frame_at["ticker"] = datetime.now(timezone.utc)
            self._last_family_monotonic["ticker"] = time.monotonic()
            self._handle_ticker(data)
        elif event_type == "kline":
            self._last_family_frame_at["kline"] = datetime.now(timezone.utc)
            self._last_family_monotonic["kline"] = time.monotonic()
            self._handle_kline(data)
        else:
            # 控制消息的回复（订阅被接受 / 被拒绝）不带 `e`。被拒绝若是**静默**的："某条流
            # 没订上"就只能靠"它就是不来数据"去猜，而那条推断离原因很远——吞掉之前必须留痕。
            control_error = parse_control_error(data)
            if control_error is not None:
                self._log_control_error(control_error)

    def _log_control_error(self, error: UpstreamControlError) -> None:
        """上游拒绝控制消息时回退 `_applied_streams`，并在当前连接生命周期内记入 `_rejected_streams` 防止无限重发。"""
        batch = self._pending_controls.pop(error.request_id, None) if error.request_id else None
        if batch is not None:
            method, streams = batch
            if method == "SUBSCRIBE":
                self._applied_streams -= frozenset(streams)
                with self._lock:
                    self._rejected_streams.update(streams)
            else:
                self._applied_streams |= frozenset(streams)
        self._control_retry_after = time.monotonic() + CONTROL_REJECT_BACKOFF_SECONDS
        if self._log_service is None:
            return
        self._log_service.warning(
            "gateway.market_stream",
            f"Upstream rejected a control message: code={error.code} id={error.request_id}"
            f" streams={list(batch[1]) if batch is not None else 'unknown'}"
            f" message={error.message}",
        )

    def _handle_ticker(self, data: Mapping[str, object]) -> None:
        parsed = parse_ticker_frame(data)
        if parsed is None:
            return
        symbol, price, raw_change, event = parsed
        with self._lock:
            if not self._ticker_is_subscribed_locked(symbol):
                return
            self._latest_tickers[symbol] = event
            self._publish(event)
        self._market_service.apply_stream_ticker(symbol, price=price, change_pct=raw_change)
        listener = self._frame_listener
        if listener is not None:
            listener(event)

    def _handle_kline(self, data: Mapping[str, object]) -> None:
        parsed = parse_kline_frame(data, log_service=self._log_service)
        if parsed is None:
            return
        symbol, timeframe, point, closed, event = parsed
        with self._lock:
            if not self._kline_is_subscribed_locked(symbol, timeframe):
                return
            self._latest_klines[(symbol, timeframe)] = event
            if closed:
                self._last_closed_klines[(symbol, timeframe)] = event
            self._publish(event)
        # 未关盘先在内存热尾即时生效；关盘落库优先交给后台单工作线程，不阻塞 WS 接收循环。
        if closed and self._kline_persister.submit(symbol, timeframe, point):
            self._market_service.apply_stream_kline(symbol, timeframe, point, False)
        else:
            self._market_service.apply_stream_kline(symbol, timeframe, point, closed)
        listener = self._frame_listener
        if listener is not None:
            listener(event)

    @staticmethod
    def _ticker_symbols(symbol: str | None, watchlist: frozenset[str]) -> frozenset[str]:
        """这个订阅需要哪些 ticker 流：**自选 ∪ 当前图表标的**。

        图表标的单独加进来是有理由的：行情摘要栏的现价与 24h 在流连着时不再靠 REST 轮询，
        而 `@ticker` 若只为自选订，"查一个没加自选的标的上图"会出现"蜡烛在动、顶部价格不动"。

        **四个读者必须同源**（订阅集合、快照重放、缓存裁剪、逐客户端过滤），所以它只有一个落点：
        少改一处，那条 ticker 就会在某一扇门上被静默滤掉——表现恰好是"这个功能时好时坏"。
        """
        return watchlist | ({symbol} if symbol else set[str]())

    def _internal_desired_locked(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
        provider = self._internal_streams_provider
        if provider is None:
            return frozenset(), frozenset()
        return provider()

    def build_streams(self) -> list[str]:
        with self._lock:
            internal_tickers, internal_klines = self._internal_desired_locked()
            selected = {
                (symbol, timeframe)
                for symbol, timeframe, _ in self._subscriptions.values()
                if symbol
            } | set(internal_klines)
            ticker_symbols = {
                item
                for symbol, _, watchlist in self._subscriptions.values()
                for item in self._ticker_symbols(symbol, watchlist)
            } | set(internal_tickers)
        streams = {f"{symbol.lower()}@ticker" for symbol in ticker_symbols}
        streams.update(f"{symbol.lower()}@kline_{timeframe}" for symbol, timeframe in selected)
        return sorted(streams)

    def _snapshot_event_locked(self, client_id: str) -> StreamEvent:
        """Build a snapshot only after the client has a validated subscription."""
        subscription = self._subscriptions.get(client_id)
        if subscription is None:
            return {
                "type": "snapshot",
                "tickers": [],
                "klines": [],
                "connection": self._status,
                "event_at": self._iso_now(),
            }
        symbol, timeframe, watchlist = subscription
        ticker_symbols = self._ticker_symbols(symbol, watchlist)
        # 快照重放的 kline 事件时间统一刷新为快照时刻（而非各自的原始接收时间），
        # 使客户端 freshness 计算以快照推送为准。
        snapshot_at = self._iso_now()
        klines: list[StreamEvent] = []
        if symbol is not None:
            key = (symbol, timeframe)
            closed_ev = self._last_closed_klines.get(key)
            latest_ev = self._latest_klines.get(key)
            closed_pt = closed_ev.get("point") if closed_ev is not None else None
            latest_pt = latest_ev.get("point") if latest_ev is not None else None
            closed_ts = closed_pt.get("ts") if isinstance(closed_pt, Mapping) else None
            latest_ts = latest_pt.get("ts") if isinstance(latest_pt, Mapping) else None
            if (
                closed_ev is not None
                and isinstance(closed_ts, str)
                and isinstance(latest_ts, str)
                and closed_ts < latest_ts
            ):
                klines.append({**closed_ev, "event_at": snapshot_at})
            if latest_ev is not None:
                klines.append({**latest_ev, "event_at": snapshot_at})
        return {
            "type": "snapshot",
            "tickers": [
                event for key, event in self._latest_tickers.items() if key in ticker_symbols
            ],
            "klines": klines,
            "connection": self._status,
            "event_at": snapshot_at,
        }

    def _prune_latest_events_locked(self) -> None:
        """Retain snapshots only for active local-browser or internal subscriptions."""
        internal_tickers, internal_klines = self._internal_desired_locked()
        ticker_symbols = {
            item
            for symbol, _, watchlist in self._subscriptions.values()
            for item in self._ticker_symbols(symbol, watchlist)
        } | set(internal_tickers)
        kline_keys = {
            (symbol, timeframe)
            for symbol, timeframe, _ in self._subscriptions.values()
            if symbol is not None
        } | set(internal_klines)
        self._latest_tickers = {
            symbol: event
            for symbol, event in self._latest_tickers.items()
            if symbol in ticker_symbols
        }
        self._latest_klines = {
            key: event for key, event in self._latest_klines.items() if key in kline_keys
        }
        self._last_closed_klines = {
            key: event for key, event in self._last_closed_klines.items() if key in kline_keys
        }

    def _ticker_is_subscribed_locked(self, symbol: str) -> bool:
        internal_tickers, _ = self._internal_desired_locked()
        if symbol in internal_tickers:
            return True
        return any(
            symbol in self._ticker_symbols(subscribed_symbol, watchlist)
            for subscribed_symbol, _, watchlist in self._subscriptions.values()
        )

    def _kline_is_subscribed_locked(self, symbol: str, timeframe: str) -> bool:
        _, internal_klines = self._internal_desired_locked()
        if (symbol, timeframe) in internal_klines:
            return True
        return any(
            subscribed_symbol == symbol and subscribed_timeframe == timeframe
            for subscribed_symbol, subscribed_timeframe, _ in self._subscriptions.values()
        )

    def _set_status(self, status: StreamStatus) -> None:
        with self._lock:
            if self._status == status:
                return
            self._status = status
        self._publish(self._connection_event(status))

    def _connection_event(self, status: StreamStatus) -> StreamEvent:
        return {"type": "connection", "status": status, "event_at": self._iso_now()}

    def _publish(self, event: StreamEvent) -> None:
        with self._lock:
            queues = [
                client_queue
                for client_id, client_queue in self._queues.items()
                if self._client_accepts_event_locked(client_id, event)
            ]
        for client_queue in queues:
            self._enqueue(client_queue, event)

    def _client_accepts_event_locked(self, client_id: str, event: StreamEvent) -> bool:
        event_type = event.get("type")
        if event_type in {"connection", "alert_triggered"}:
            return True
        subscription = self._subscriptions.get(client_id)
        if subscription is None:
            return False
        symbol, timeframe, watchlist = subscription
        if event_type == "ticker":
            return event.get("symbol") in self._ticker_symbols(symbol, watchlist)
        if event_type == "kline":
            return symbol is not None and (event.get("symbol"), event.get("timeframe")) == (
                symbol,
                timeframe,
            )
        return True

    @staticmethod
    def _enqueue(client_queue: StreamClientQueue, event: StreamEvent) -> None:
        client_queue.put_nowait(event)

    @staticmethod
    def _drain_queue(client_queue: StreamClientQueue) -> None:
        client_queue.clear()

    def _close_active_connection(self) -> None:
        self._close_connection(self._active_connection)

    @staticmethod
    def _close_connection(connection: object | None) -> None:
        closer = getattr(connection, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception as exc:
                logging.getLogger(__name__).debug("market stream socket close error: %s", exc)

    @staticmethod
    def _normalize_symbol(value: object) -> str:
        return normalize_stream_symbol(value)

    @staticmethod
    def _iso_now() -> str:
        return iso_utc_now()
