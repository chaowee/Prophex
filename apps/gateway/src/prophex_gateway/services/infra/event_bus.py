from __future__ import annotations

import bisect
import json
import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timezone
from threading import Lock
from typing import Any

from pydantic import ValidationError

from prophex_gateway.models.tasks import RuntimeEvent
from prophex_gateway.services.infra.protocols import StorageBackend

logger = logging.getLogger(__name__)

_CACHE_LIMIT = 1000


class EventBus:
    """In-memory event cache consumed by task polling endpoints."""

    def __init__(
        self,
        storage: StorageBackend | None = None,
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._last_seq: dict[str, int] = defaultdict(int)
        self._event_cache: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._cache_complete: set[str] = set()
        self._lock = Lock()
        self._storage = storage
        self._now = now or (lambda: datetime.now(timezone.utc))

    def append(
        self, task_id: str, session_id: str, event_type: str, payload: dict[str, Any] | None = None
    ) -> RuntimeEvent:
        with self._lock:
            next_seq = self._last_seq[task_id] + 1
            event = RuntimeEvent(
                seq=next_seq,
                event_type=event_type,
                task_id=task_id,
                session_id=session_id,
                created_at=self._now(),
                payload=payload or {},
            )
            dumped = event.model_dump(mode="json")
            if self._storage is not None:
                self._storage.append_runtime_task_event(
                    task_id,
                    next_seq,
                    json.dumps(dumped, ensure_ascii=True),
                    event.created_at.isoformat(),
                )
            self._last_seq[task_id] = next_seq
            if next_seq == 1:
                self._cache_complete.add(task_id)
            self._event_cache[task_id].append(dumped)
            if len(self._event_cache[task_id]) > _CACHE_LIMIT:
                self._event_cache[task_id] = self._event_cache[task_id][-_CACHE_LIMIT:]
        return event

    def get_events_after_seq(self, task_id: str, after_seq: int) -> list[dict[str, Any]]:
        with self._lock:
            is_complete = task_id in self._cache_complete
            snapshot = list(self._event_cache.get(task_id, []))
        if is_complete:
            if not snapshot:
                return []
            earliest_seq = int(snapshot[0].get("seq", 1))
            if after_seq >= earliest_seq - 1:
                index = bisect.bisect_right(
                    snapshot, after_seq, key=lambda item: item.get("seq", 0)
                )
                return snapshot[index:]
        if self._storage is not None:
            persisted = self._decode_persisted_events(
                self._storage.list_runtime_task_events(task_id, after_seq)
            )
            if persisted:
                return persisted
        index = bisect.bisect_right(snapshot, after_seq, key=lambda event: event.get("seq", 0))
        return snapshot[index:]

    def restore_task(self, task_id: str) -> None:
        if self._storage is None:
            return
        persisted = self._decode_persisted_events(self._storage.list_runtime_task_events(task_id))
        max_seq = self._storage.max_runtime_task_event_seq(task_id)
        with self._lock:
            self._last_seq[task_id] = max_seq
            if persisted:
                self._event_cache[task_id] = persisted[-_CACHE_LIMIT:]
            if len(persisted) < _CACHE_LIMIT:
                self._cache_complete.add(task_id)
            else:
                self._cache_complete.discard(task_id)

    @staticmethod
    def _decode_persisted_events(payloads: list[str]) -> list[dict[str, Any]]:
        decoded: list[dict[str, Any]] = []
        for payload in payloads:
            try:
                raw = json.loads(payload)
                decoded.append(RuntimeEvent.model_validate(raw).model_dump(mode="json"))
            except (json.JSONDecodeError, TypeError, ValidationError) as exc:
                logger.warning(
                    "Dropping a corrupt persisted runtime event (%d chars): %s", len(payload), exc
                )
                continue
        return decoded

    def clear_task(self, task_id: str) -> None:
        with self._lock:
            self._last_seq.pop(task_id, None)
            self._event_cache.pop(task_id, None)
            self._cache_complete.discard(task_id)

    def clear(self) -> None:
        with self._lock:
            self._last_seq.clear()
            self._event_cache.clear()
            self._cache_complete.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "total_events": sum(len(events) for events in self._event_cache.values()),
                "active_tasks": len(self._event_cache),
            }
