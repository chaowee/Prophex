"""JSON 序列化兜底：把 `datetime` 写成 ISO 文本，其余未知对象写成字符串。

工具结果与事件日志落库共用同一口径，避免一处给 ISO、一处给 `str(datetime)` 的两种表示。
"""

from __future__ import annotations

from datetime import datetime


def json_default(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)
