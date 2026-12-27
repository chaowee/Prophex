"""回环主机名表：本地监听、代理解析与外部抓取校验共用同一组字面量。"""

from __future__ import annotations

from typing import Final

LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"127.0.0.1", "localhost", "::1"})
