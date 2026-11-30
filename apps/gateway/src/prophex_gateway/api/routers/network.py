from __future__ import annotations

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import get_runtime, require_local_token
from prophex_gateway.models.common import DataEnvelope
from prophex_gateway.models.system import NetworkReconnectResponse
from prophex_gateway.runtime import GatewayRuntime

router = APIRouter(prefix="/api/v1", tags=["network"], dependencies=[Depends(require_local_token)])


@router.post("/network/reconnect", response_model=DataEnvelope[NetworkReconnectResponse])
def reconnect_network(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[NetworkReconnectResponse]:
    """用户显式重连：重读系统代理并重建所有上游连接。

    它不改变任何"当前是否可用"的判据；行情/模型各自的结论由同一次响应带回，
    前端仍以诊断轮询为最终状态来源。
    """
    return DataEnvelope(data=runtime.reconnect_upstreams())
