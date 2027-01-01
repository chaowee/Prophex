"""ISO 字符串与 epoch 毫秒之间的三个转换：本库唯一的时间口径。

**为什么单独成文件**：库里存 epoch 毫秒（主键要能按范围比较），上下游一律用 ISO 字符串，
所以这三种转换在本层出现得很频繁（每个边界、每次落库、每次读回）。它们散在 `store` 与
`fetch` 各一份的话，**两份时间口径就是两个真相**，一处改了另一处不改，表现为"差一根"或"差
一小时"这类只在边界露头的错。本模块只做时间换算，不读取当前时刻；需要当前时刻的业务服务经
`services.infra.clock` 注入的 `Clock` 读取（默认 `SYSTEM_CLOCK`）。

**为什么允许重复 import 同一模块而不合并到 `coverage`**：`coverage` 是纯逻辑（缺口推演），
它刻意不碰时间；时间转换是独立的一层，只有需要与外部世界对齐的地方才用它。
"""

from __future__ import annotations

from datetime import UTC, datetime


def parse_iso_datetime(value: str) -> datetime:
    """解析 ISO 8601 时间戳（兼容尾随 `Z`），无时区输入统一按 UTC 解释。"""
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def iso_to_epoch_ms(value: str) -> int:
    """ISO 字符串 → epoch 毫秒。**无时区的输入按 UTC 解释**（上游给的都带 tz，这条是兜底）。"""
    return int(parse_iso_datetime(value).timestamp() * 1000)


def epoch_ms_to_iso(value: int) -> str:
    return datetime.fromtimestamp(value / 1000, tz=UTC).isoformat()


def datetime_to_epoch_ms(value: datetime) -> int:
    """datetime → epoch 毫秒。**无时区的输入按 UTC 解释**，与 `iso_to_epoch_ms` 同口径。"""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return int(value.astimezone(UTC).timestamp() * 1000)
