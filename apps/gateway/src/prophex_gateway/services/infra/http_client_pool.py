from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import httpx

from prophex_gateway.services.infra.proxy import ProxyRuntime


def build_pooled_client(
    *,
    client_factory: Callable[[], httpx.Client] | None,
    proxy_runtime: ProxyRuntime,
    transport: httpx.BaseTransport | None = None,
    timeout: httpx.Timeout | None = None,
    target_url: str | None = None,
) -> httpx.Client:
    """按客户端配置构造一枚可供代际池持有的 client：显式工厂优先，其次 transport，最后按代理计划直连/走代理。"""
    if client_factory is not None:
        return client_factory()
    if transport is not None:
        return httpx.Client(transport=transport)
    return proxy_runtime.build_client(timeout=timeout, target_url=target_url)


@dataclass(eq=False)
class _Generation:
    client: httpx.Client
    in_flight: int = 0
    retired: bool = False


class HttpClientPool:
    """按代际持有 httpx.Client。

    重连时先建新 client、再交换；旧代只有在**所有在飞请求释放**后才关闭。这样长请求
    （分析、Chat 流）不会因为一次重连被半路掐断，新请求则立刻走新代。

    `generation` 给出代理计划的代际（`ProxyRuntime.generation`）：借出前发现代际变了就
    先换一代——系统代理变了不需要等人点重连，下一个请求自动走新出口。传 `None` 表示
    不自动换代，只服务显式 `reconfigure` 的场合。
    """

    def __init__(
        self,
        factory: Callable[[], httpx.Client],
        *,
        generation: Callable[[], int] | None = None,
    ) -> None:
        self._factory = factory
        self._generation_provider = generation
        self._lock = threading.Lock()
        self._built_at_generation = generation() if generation is not None else None
        self._current = _Generation(factory())
        self._retired: set[_Generation] = set()
        self._ephemeral: set[httpx.Client] = set()
        self._generation = 1
        self._closed = False

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @contextmanager
    def lease(self) -> Iterator[httpx.Client]:
        if self._generation_provider is not None and (
            self._generation_provider() != self._built_at_generation
        ):
            # 并发下可能换两次：后一次把前一次的新代立刻退役（在飞为零直接关），
            # 代价只是一个多余的 client，不会有人借到半路被关的代。
            self.reconfigure()
        with self._lock:
            if self._closed:
                raise RuntimeError("http_client_pool_closed")
            generation = self._current
            generation.in_flight += 1
        close_client: httpx.Client | None = None
        try:
            yield generation.client
        finally:
            with self._lock:
                generation.in_flight -= 1
                if generation.retired and generation.in_flight == 0:
                    self._retired.discard(generation)
                    close_client = generation.client
            if close_client is not None:
                close_client.close()

    @contextmanager
    def lease_for_url(
        self,
        proxy_runtime: ProxyRuntime,
        target_url: str,
        *,
        force_pool: bool = False,
        timeout: httpx.Timeout | None = None,
    ) -> Iterator[tuple[httpx.Client, bool]]:
        """按目标 URL 租借 client；出口与默认计划不同时建可停机中断的临时 client。"""
        if force_pool:
            with self.lease() as pooled:
                yield pooled, True
            return
        default_plan = proxy_runtime.current()
        target_plan = proxy_runtime.current_for(target_url)
        if target_plan.egress_fingerprint != default_plan.egress_fingerprint:
            with self._lock:
                if self._closed:
                    raise RuntimeError("http_client_pool_closed")
            dedicated = proxy_runtime.build_client(timeout=timeout, target_url=target_url)
            with self._lock:
                if self._closed:
                    dedicated.close()
                    raise RuntimeError("http_client_pool_closed")
                self._ephemeral.add(dedicated)
            try:
                yield dedicated, target_plan.is_direct
            finally:
                with self._lock:
                    self._ephemeral.discard(dedicated)
                dedicated.close()
            return
        with self.lease() as pooled:
            yield pooled, target_plan.is_direct

    def reconfigure(self, factory: Callable[[], httpx.Client] | None = None) -> int:
        """换一代 client；构造失败不动旧代，调用方可以保持上一份可用连接。"""
        # 必须在构造新 client 前采样代理代际：若构造期间代理再次变更，下一次 lease 仍能感知换代。
        sampled_generation = (
            self._generation_provider() if self._generation_provider is not None else None
        )
        builder = factory or self._factory
        new_client = builder()
        close_client: httpx.Client | None = None
        with self._lock:
            if self._closed:
                new_client.close()
                raise RuntimeError("http_client_pool_closed")
            if (
                factory is None
                and self._generation_provider is not None
                and sampled_generation is not None
                and self._built_at_generation is not None
                and sampled_generation <= self._built_at_generation
            ):
                next_gen = self._generation
                close_client = new_client
            else:
                old = self._current
                old.retired = True
                self._retired.add(old)
                self._current = _Generation(new_client)
                self._generation += 1
                next_gen = self._generation
                if self._generation_provider is not None:
                    self._built_at_generation = sampled_generation
                if old.in_flight == 0:
                    self._retired.discard(old)
                    close_client = old.client
        if close_client is not None:
            close_client.close()
        return next_gen

    def close(self) -> None:
        """停机路径：拒绝新 lease，关闭当前与退役代（在飞请求会被打断，这是停机语义）。"""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            generations = [self._current, *self._retired]
            self._retired.clear()
            ephemeral = list(self._ephemeral)
            self._ephemeral.clear()
        for generation in generations:
            generation.client.close()
        for client in ephemeral:
            client.close()
