from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class DataEnvelope(BaseModel, Generic[T]):
    data: T


class ListEnvelope(BaseModel, Generic[T]):
    items: list[T]
    total: int


class OperationResponse(BaseModel):
    ok: bool = True
    message: str


class ApiError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: str
    message: str
    # 可选 detail 字段，用于携带额外的错误上下文
    # （如请求体校验错误列表）。统一所有错误信封为 ApiError.model_dump。
    detail: Any | None = None
