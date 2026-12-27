"""Fixed clock test double: independent wall and monotonic timelines with recorded sleeps."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


class FixedClock:
    def __init__(
        self,
        *,
        wall: datetime | None = None,
        monotonic: float = 1000.0,
    ) -> None:
        self.wall = wall if wall is not None else datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
        self._monotonic = monotonic
        self.sleeps: list[float] = []

    def now(self) -> datetime:
        return self.wall

    def now_ms(self) -> int:
        return int(self.wall.timestamp() * 1000)

    def now_iso(self) -> str:
        return self.wall.isoformat()

    def monotonic(self) -> float:
        return self._monotonic

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.advance(seconds)

    def advance(self, seconds: float) -> None:
        self.wall = self.wall + timedelta(seconds=seconds)
        self._monotonic += seconds

    def set_wall(self, value: datetime) -> None:
        self.wall = value

    def set_monotonic(self, value: float) -> None:
        self._monotonic = value
