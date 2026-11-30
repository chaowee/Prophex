"""百分数读法：空、非数、非正、超过 100 都读不出来。

`TradingProfileSettings` 的写入口与 `PositionInputs.risk_per_trade` 的写入口共用这一条判据；
它住在 `models` 里、不依赖任何一侧，避免 `settings.py` 与 `tasks.py` 互相导入。
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

STRICT_DECIMAL_PATTERN = re.compile(r"^\d+(?:\.\d+)?$")


def readable_percent(value: object) -> str | None:
    """一个**能当百分数念出来**的值；读不出（空、非十进制小数、非正、超 100）时 `None`。"""
    text = str(value or "").strip()
    if not text or not STRICT_DECIMAL_PATTERN.fullmatch(text):
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    if amount <= 0 or amount > Decimal("100"):
        return None
    return text
