from __future__ import annotations

from fastapi import APIRouter

from prophex_gateway.models.common import OperationResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=OperationResponse)
def health() -> OperationResponse:
    return OperationResponse(message="Gateway is healthy")
