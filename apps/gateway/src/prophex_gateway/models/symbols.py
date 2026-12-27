from __future__ import annotations

import re

# 交易对代码会被用作行情库文件名；所有入口都经 parse_symbol 归一化后按同一规则校验。
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{2,20}$")


def normalize_symbol_code(value: str) -> str:
    return value.strip().upper()


def is_valid_symbol(value: str) -> bool:
    return SYMBOL_PATTERN.fullmatch(value) is not None


def validate_symbol_format(value: str) -> str:
    if not SYMBOL_PATTERN.fullmatch(value):
        display = value[:32] + "…" if len(value) > 32 else value
        raise ValueError(
            f"Invalid symbol format: '{display}'. Expected 2-20 uppercase letters/digits (e.g., BTCUSDT)."
        )
    return value


def parse_symbol(value: str) -> str:
    return validate_symbol_format(normalize_symbol_code(value))
