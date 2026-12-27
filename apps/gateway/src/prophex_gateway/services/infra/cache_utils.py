from __future__ import annotations

from collections import OrderedDict
from threading import Lock
from typing import Generic, TypeVar

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

T = TypeVar("T")


class TTLLRUCache(Generic[T]):
    """LRU 淘汰 + TTL 过期的缓存容器。threading.Lock 保证跨线程读写安全。"""

    def __init__(
        self,
        max_size: int = 100,
        ttl_seconds: float = 60,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._max_size = max_size
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._store: OrderedDict[str, tuple[T, float]] = OrderedDict()
        self._lock = Lock()

    def get(self, key: str) -> T | None:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, timestamp = entry
            if self._clock.monotonic() - timestamp > self._ttl_seconds:
                del self._store[key]
                return None
            self._store.move_to_end(key)
            return value

    def set(self, key: str, value: T) -> None:
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (value, self._clock.monotonic())
            if len(self._store) > self._max_size:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
