"""行情数据路由：覆盖检查（GET）与显式下载（POST + 轮询进度 + 取消）。

与自选 / 任务路由同一套形状：token 依赖挂在 router 上，错误统一走 `ApiError` 信封，
成功走 `DataEnvelope` / `ListEnvelope`。未知任务 id 是**明确的 404**：任务状态只在内存里，
网关重启后旧 id 一律未知，那是事实而不是服务坏了——报 500 会把它说成故障。

下载本身是异步的：`POST` 只建任务并立刻返回初始进度，调用方拿 `job_id` 轮询
`GET /downloads/{id}`（与 `GET /tasks/{id}` 同一形状）。同一时刻只允许一个下载在跑：已有非终态
任务时 `POST` 回 **409 `download_already_running`**，响应里带着那个在跑任务的 `job_id`
（`ApiError.detail`）——调用方该做的是**接管它的进度**（`GET` 同一个 id），而不是把这当成失败。

`job_id` 只经 409 的响应体到过客户端，所以**重挂**的调用方（本地刷新、切页都会重挂）拿不到它：
`GET /downloads/active` 就是给它的一句"现在有没有在跑的任务"（与 `GET /tasks/active` 同一形状），
没有就是 `null`。任务态只在内存里，网关重启后它也答 `null`——那是事实，不是故障。
"""

from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import (
    get_market_download_service,
    get_market_storage_service,
    get_output_language,
    require_local_token,
)
from prophex_gateway.api.routers._shared import raise_api_error, raise_market_unavailable
from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.error_codes import (
    DOWNLOAD_ALREADY_RUNNING,
    GATEWAY_SHUTTING_DOWN,
    MARKET_STORE_BUSY,
    MARKET_STORE_IN_USE,
    MARKET_STORE_NOT_FOUND,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.market_data import (
    MarketDataCoverage,
    MarketDataEarliestKnownProbe,
    MarketDataEarliestKnownRequest,
    MarketDownloadJob,
    MarketDownloadRequest,
    MarketStorageReport,
    MarketStoreDeleteResult,
)
from prophex_gateway.services.infra.store_errors import (
    InvalidSymbolError,
    StoreFileBusyError,
    UnknownStoreError,
)
from prophex_gateway.services.market.market_download_service import (
    DownloadAlreadyRunningError,
    DownloadShuttingDownError,
    MarketDownloadService,
    SymbolNotInWatchlistError,
    UnknownDownloadJobError,
    UnknownTimeframeError,
)
from prophex_gateway.services.market.market_storage_service import (
    MarketStorageService,
    StoreInUseError,
)

router = APIRouter(
    prefix="/api/v1/market-data", tags=["market-data"], dependencies=[Depends(require_local_token)]
)


def _raise_invalid_timeframe(exc: UnknownTimeframeError, language: OutputLanguage) -> NoReturn:
    """未知周期是**参数不成立**（422），不是行情不可用。"""
    raise_api_error(
        422,
        "invalid_timeframe",
        resolve_error_message("invalid_timeframe_detail", language, detail=str(exc)),
        cause=exc,
    )


def _raise_symbol_not_watchlisted(
    exc: SymbolNotInWatchlistError, language: OutputLanguage
) -> NoReturn:
    """不在自选里是**调用方选错了范围**（400），与上游可不可达无关。"""
    raise_api_error(
        400,
        "symbol_not_watchlisted",
        resolve_error_message("symbol_not_watchlisted", language, detail=str(exc)),
        cause=exc,
    )


def _job_or_404(
    market_download_service: MarketDownloadService, job_id: str, language: OutputLanguage
) -> MarketDownloadJob:
    try:
        return market_download_service.job_progress(job_id)
    except UnknownDownloadJobError as exc:
        raise_api_error(
            404,
            "download_not_found",
            resolve_error_message("download_not_found", language),
            cause=exc,
        )


@router.get("/coverage", response_model=ListEnvelope[MarketDataCoverage])
def get_coverage(
    market_download_service: MarketDownloadService = Depends(get_market_download_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[MarketDataCoverage]:
    try:
        items = market_download_service.coverage()
    except ValueError as exc:
        raise_market_unavailable(exc, language)
    return ListEnvelope(items=items, total=len(items))


@router.get("/storage", response_model=DataEnvelope[MarketStorageReport])
def get_storage(
    market_storage_service: MarketStorageService = Depends(get_market_storage_service),
) -> DataEnvelope[MarketStorageReport]:
    """本机行情库的容量读数：总量、所在卷剩余空间、低空间判断与逐库占用。

    它只是**读数**：随响应返回的 `low_space` 只驱动界面那一条提醒，不构成下载闸门。
    """
    return DataEnvelope(data=market_storage_service.report())


@router.delete("/stores/{symbol}", response_model=DataEnvelope[MarketStoreDeleteResult])
def delete_store(
    symbol: str,
    market_storage_service: MarketStorageService = Depends(get_market_storage_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MarketStoreDeleteResult]:
    """删除一个交易对的行情库（破坏性操作，不可撤销）。

    三种拒绝各有各的语义：格式不成立（422）、根本没有这个库（404）、下载正在写它或文件
    被占用（409）。它们都与"行情源不可用"无关，因此不走 503。
    """
    try:
        result = market_storage_service.delete(symbol)
    except InvalidSymbolError as exc:
        raise_api_error(
            422,
            "invalid_symbol",
            resolve_error_message("invalid_symbol", language),
            cause=exc,
        )
    except UnknownStoreError as exc:
        raise_api_error(
            404,
            MARKET_STORE_NOT_FOUND,
            resolve_error_message("market_store_not_found", language),
            cause=exc,
        )
    except StoreInUseError as exc:
        raise_api_error(
            409,
            MARKET_STORE_IN_USE,
            resolve_error_message(
                "market_store_in_use", language, job_id=exc.job_id, symbol=exc.symbol
            ),
            cause=exc,
            detail={"job_id": exc.job_id},
        )
    except StoreFileBusyError as exc:
        raise_api_error(
            409,
            MARKET_STORE_BUSY,
            resolve_error_message("market_store_busy", language),
            cause=exc,
        )
    return DataEnvelope(data=result)


@router.post("/earliest-known", response_model=DataEnvelope[MarketDataEarliestKnownProbe])
def reprobe_earliest_known(
    payload: MarketDataEarliestKnownRequest,
    market_download_service: MarketDownloadService = Depends(get_market_download_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MarketDataEarliestKnownProbe]:
    """重探一个 `(交易对, 周期)` 的上游起点：一次 `limit=1` 的上游请求。

    它是一次"为了一个事实"的问句，不是下载：**不占下载闸门**，也不改台账里更早的值。
    答语里两个事实分开（这次问到什么 / 台账此刻记着什么）——`probed=false` 是"这次没问到"，
    不许读成"上游没有更旧的"。
    """
    try:
        result = market_download_service.reprobe_earliest_known(payload.symbol, payload.timeframe)
    except UnknownTimeframeError as exc:
        _raise_invalid_timeframe(exc, language)
    except SymbolNotInWatchlistError as exc:
        _raise_symbol_not_watchlisted(exc, language)
    except ValueError as exc:
        raise_market_unavailable(exc, language)
    return DataEnvelope(data=result)


@router.post("/downloads", response_model=DataEnvelope[MarketDownloadJob])
def start_download(
    payload: MarketDownloadRequest,
    market_download_service: MarketDownloadService = Depends(get_market_download_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MarketDownloadJob]:
    try:
        job = market_download_service.start_download(
            payload.symbols, payload.timeframes, payload.depth
        )
    except UnknownTimeframeError as exc:
        _raise_invalid_timeframe(exc, language)
    except SymbolNotInWatchlistError as exc:
        _raise_symbol_not_watchlisted(exc, language)
    except DownloadShuttingDownError as exc:
        raise_api_error(
            503,
            GATEWAY_SHUTTING_DOWN,
            resolve_error_message("gateway_shutting_down", language),
            cause=exc,
        )
    except DownloadAlreadyRunningError as exc:
        # 409 不是失败：它点名了**在跑**的那个任务，调用方（前端）据此接管它的进度。所以这句
        # 文案说清两件事就够了——本次没有开始新的下载、拿这个 id 可以查到它；不承诺任何重试。
        raise_api_error(
            409,
            DOWNLOAD_ALREADY_RUNNING,
            resolve_error_message("download_already_running", language, job_id=exc.job_id),
            cause=exc,
            detail={"job_id": exc.job_id, "status": exc.status},
        )
    except ValueError as exc:
        # 行情源不可用：下载必须能问到上游。闸门由 `MarketDownloadService` 显式承担
        # （自选列表在离线时仍可读），文案与码沿用行情读取那一套。
        raise_market_unavailable(exc, language)
    return DataEnvelope(data=job)


# ⚠️ 这条路由**必须声明在 `GET /downloads/{job_id}` 之前**：FastAPI 按声明顺序匹配，顺序反了
# 的话 `active` 会被 `{job_id}` 当成一个任务 id 吃掉，于是这条请求永远回 404「未找到下载任务」
# ——把"现在有没有在跑的下载"答成"你要的那个下载不存在"。
@router.get("/downloads/active", response_model=DataEnvelope[MarketDownloadJob | None])
def get_active_download(
    market_download_service: MarketDownloadService = Depends(get_market_download_service),
) -> DataEnvelope[MarketDownloadJob | None]:
    """当前在跑的下载（没有就是 `null`），供**重挂**的调用方重新接上它。

    为什么需要它：`job_id` 只经 409 的响应体到过客户端（见 `start_download`），面板一重挂就再也
    找不回那个正在跑的任务，只能显示"没有下载"而库里正在涨。这是只读的一句询问，不改任何状态。

    任务态只在内存里，网关重启后一律答 `null`：那表示"这个进程不知道"，不是"没有下载"，而调用方
    重发一次同样的下载请求就是续传（见服务模块 docstring）。
    """
    return DataEnvelope(data=market_download_service.active_job())


@router.get("/downloads/{job_id}", response_model=DataEnvelope[MarketDownloadJob])
def get_download(
    job_id: str,
    market_download_service: MarketDownloadService = Depends(get_market_download_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MarketDownloadJob]:
    return DataEnvelope(data=_job_or_404(market_download_service, job_id, language))


@router.post("/downloads/{job_id}/cancel", response_model=DataEnvelope[MarketDownloadJob])
def cancel_download(
    job_id: str,
    market_download_service: MarketDownloadService = Depends(get_market_download_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MarketDownloadJob]:
    try:
        job = market_download_service.cancel_download(job_id)
    except UnknownDownloadJobError as exc:
        raise_api_error(
            404,
            "download_not_found",
            resolve_error_message("download_not_found", language),
            cause=exc,
        )
    return DataEnvelope(data=job)
