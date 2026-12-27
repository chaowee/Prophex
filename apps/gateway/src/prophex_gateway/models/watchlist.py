from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from prophex_gateway.models.symbols import parse_symbol


class WatchlistAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=1)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return parse_symbol(value)


class WatchlistReorderRequest(BaseModel):
    """整张列表的新顺序。

    请求的是**完整顺序**而不是"把 A 挪到 B 前面"：整表替换是幂等的，重发同一份顺序
    不会产生第二次效果；服务端也能用集合相等直接判出"客户端拿着过期列表"。
    """

    model_config = ConfigDict(extra="forbid")

    symbols: list[str]

    @field_validator("symbols")
    @classmethod
    def _validate_symbols(cls, values: list[str]) -> list[str]:
        return [parse_symbol(value) for value in values]
