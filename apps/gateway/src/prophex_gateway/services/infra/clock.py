"""显式时钟接口：业务服务通过注入的 Clock 读取当前时间，测试使用固定实现。

两个时间轴必须分开：墙钟（`now`/`now_ms`/`now_iso`）用于落库时间戳与新鲜度判定，
单调钟（`monotonic`）用于退避、超时与静默检测，不受系统对时跳变影响。
生产默认 `SYSTEM_CLOCK`；任何服务都不得绕过它直接读系统时间。
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Final, Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...

    def now_ms(self) -> int: ...

    def now_iso(self) -> str: ...

    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def now_ms(self) -> int:
        return int(self.now().timestamp() * 1000)

    def now_iso(self) -> str:
        return self.now().isoformat()

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


SYSTEM_CLOCK: Final[Clock] = SystemClock()
