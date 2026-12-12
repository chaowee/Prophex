from __future__ import annotations

import logging
import os
import secrets
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from prophex_gateway.local_runtime_permissions import ensure_owner_can_replace, restrict_to_owner
from prophex_gateway.models.settings import DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)


def default_state_dir() -> Path:
    """未配置 `PROPHEX_STATE_DIR` 时的状态目录；`AppSettings.load` 与维护命令共用这一处。"""
    return Path(os.getenv("PROPHEX_STATE_DIR", Path.cwd() / ".runtime" / "local-state"))


def default_database_file() -> Path:
    return default_state_dir() / "prophex.db"


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        # 环境变量已设置但值非法时不应静默回退默认值，否则会掩盖配置错误
        # （如 PROPHEX_PORT=abc 会让服务在默认端口启动而非失败）。
        raise ValueError(f"Invalid int for env var {name}={raw!r}, expected an integer") from None


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"Invalid float for env var {name}={raw!r}, expected a number") from None


# `PROPHEX_STOP_WAIT_SECONDS` 的**唯一读者**。它曾有两个各自 getenv 的主人
# （这里与 `local_runtime_core._wait_for_process_exit` 的兜底），各自抄了一份 `5.0`。
DEFAULT_STOP_WAIT_SECONDS: float = 5.0


def resolve_stop_wait_seconds() -> float:
    return _env_float("PROPHEX_STOP_WAIT_SECONDS", DEFAULT_STOP_WAIT_SECONDS)


_WEB_LOG_LEVELS = frozenset({"debug", "info", "warn", "error"})
_WEB_LOG_LEVEL_ALIASES = {"warning": "warn", "critical": "error", "trace": "debug"}


def _normalize_web_log_level(value: str) -> str:
    """浏览器只认识 debug/info/warn/error；别的词表不硬塞，退回 info。"""
    normalized = value.strip().lower()
    normalized = _WEB_LOG_LEVEL_ALIASES.get(normalized, normalized)
    return normalized if normalized in _WEB_LOG_LEVELS else "info"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off", ""}:
        return False
    raise ValueError(
        f"Invalid bool for env var {name}={raw!r}, expected one of: 1/true/yes/on, 0/false/no/off"
    ) from None


class GatewayPaths(BaseModel):
    state_dir: Path
    discovery_file: Path
    database_file: Path
    # 行情库目录：每个交易对一个 `.db`（K 线 + 覆盖台账），与业务库分开。默认
    # `state_dir / "market-data"`，可用 `PROPHEX_MARKET_DATA_DIR` 覆盖。
    market_data_dir: Path
    # 宏观与公开期权只读缓存库：与业务库、行情库分离。
    macro_database_file: Path
    # 供外部 SOTA 模型/Agent 读取的确定性战略事实快照目录（零密钥）。
    research_context_dir: Path
    log_file: Path
    diagnostics_export_dir: Path


class AppSettings(BaseModel):
    """运行时配置。

    默认值的**唯一来源是 `load`**：它从环境变量或代码内常量构造每一个字段。
    因此这里的 Field 只声明类型、别名与校验，不再重复写 `default=`——重复的默认值
    会与 `load` 里的字面量各自漂移，而没有任何门禁能发现这种漂移。
    唯一例外是 `max_stream_clients`：它不是环境变量配置项，`load` 不传值。

    **这里不是"启动后仍在生效的配置"的全集**：`provider_request_timeout_seconds` 只是启动前
    兜底值（见该字段上的注释）。分析全局超时不在本模型里：`runtime.startup` 与
    `task_service` 用的都是持久化的 `workflow_defaults`。
    """

    # populate_by_name=True 允许 load 用字段名（如 token=...）而非 alias
    # （如 PROPHEX_LOCAL_TOKEN=...）传入值。非死配置。
    model_config = {"populate_by_name": True}

    host: str = Field(alias="PROPHEX_HOST")
    port: int = Field(alias="PROPHEX_PORT")
    version: str = Field(alias="PROPHEX_VERSION")
    app_name: str = Field(alias="PROPHEX_APP_NAME")
    environment: str = Field(alias="PROPHEX_ENV")
    token: str = Field(min_length=12, alias="PROPHEX_LOCAL_TOKEN")
    web_allowed_origins: list[str] = Field(alias="PROPHEX_WEB_ALLOWED_ORIGINS")
    # 由网关同源托管已构建的前端产物；桌面便携宿主启动时置真并指向 `app/web`。
    serve_web: bool = Field(alias="PROPHEX_SERVE_WEB")
    web_dist_dir: Path | None = Field(alias="PROPHEX_WEB_DIST")
    # 由 Tauri 桌面宿主启动时置真：开放 WebView2 本地 IPC 连接并向前端宣告桌面宿主能力。
    desktop_host: bool = Field(alias="PROPHEX_DESKTOP_HOST")
    # 浏览器控制台级别；与网关 LogService、uvicorn 的级别词表分开，不互相冒充。
    web_log_level: str = Field(alias="PROPHEX_WEB_LOG_LEVEL")
    default_deepseek_api_key: str | None = Field(alias="PROPHEX_DEEPSEEK_API_KEY")
    stop_wait_seconds: float = Field(alias="PROPHEX_STOP_WAIT_SECONDS")
    max_gateway_port_candidates: int = Field(alias="PROPHEX_MAX_GATEWAY_PORT_CANDIDATES")
    # 仅在位于会覆写 X-Forwarded-For 的可信反向代理后端时开启；
    # load 默认 False，以防直连或代理未覆写该头时被伪造绕过限流。
    trust_forwarded_for: bool = Field(alias="PROPHEX_TRUST_FORWARDED_FOR")
    binance_base_url: str = Field(alias="PROPHEX_BINANCE_BASE_URL")
    binance_spot_base_url: str = Field(
        default="https://data-api.binance.vision",
        alias="PROPHEX_BINANCE_SPOT_BASE_URL",
    )
    binance_archive_base_url: str = Field(
        default="https://data.binance.vision",
        alias="PROPHEX_BINANCE_ARCHIVE_BASE_URL",
    )
    # **必须带分组段**（默认 `wss://fstream.binance.com/market`）：Binance 期货 WebSocket
    # 的路由按组划分，无分组的老端点（`/ws`、`/stream`）**只推 `/public` 组**
    # （`@bookTicker` / `@depth` 那几族）——而本服务订的 `@ticker` 与 `@kline_*` 属 **`/market` 组**。
    # 挂在老端点上的表现是"连接正常、握手成功、一帧不来"。
    # 这个形态的排错顺序是：**先看端点/分组是不是又变了**，再去看网络。
    binance_stream_url: str = Field(alias="PROPHEX_BINANCE_STREAM_URL")
    binance_request_weight_budget_per_minute: int = Field(
        alias="PROPHEX_BINANCE_REQUEST_WEIGHT_BUDGET_PER_MINUTE",
    )
    candle_cache_max_pages_per_request: int = Field(alias="PROPHEX_CANDLE_CACHE_MAX_PAGES")
    # **自动填充上限**：库不再裁剪任何行，这个值只约束图表
    # 自动补数能往回取多深（锚点是"现在"）。更深的历史由**显式下载**路径提供，那条路径**已接线**
    # （`services/market/market_download_service.py` 的 `MarketDownloadService` 经同一个 `ensure_range`
    # 入口取数，并**刻意传 `max_pages=None`**）——所以显式下载**不受**本值约束，本值只约束自动补数。
    candle_auto_fill_limit: int = Field(alias="PROPHEX_CANDLE_AUTO_FILL_LIMIT")
    # **启动前兜底值**：`DeepSeekProviderClient.__init__` 用它给 httpx 客户端定初始超时，
    # 默认与设置层同源（`DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS`）；`runtime.startup`
    # 再用持久化的 `workflow_defaults.provider_request_timeout_seconds` 覆盖。运行期改这个
    # 环境变量不影响任何请求；运行期唯一入口是设置页的持久化设置。
    provider_request_timeout_seconds: int = Field(alias="PROPHEX_PROVIDER_TIMEOUT")
    log_max_bytes: int = Field(alias="PROPHEX_LOG_MAX_BYTES")
    log_max_backup_count: int = Field(alias="PROPHEX_LOG_BACKUP_COUNT")
    persona_executor_max_workers: int = Field(alias="PROPHEX_PERSONA_MAX_WORKERS")
    #: 有界执行队列的长度。唯一读者是 `AppSettings`，与其余三个旋钮同族（不绕过设置层）。
    persona_max_queue_size: int = Field(alias="PROPHEX_PERSONA_MAX_QUEUE_SIZE")
    persona_cache_ttl_seconds: float = Field(alias="PROPHEX_PERSONA_CACHE_TTL")
    persona_cache_max_entries: int = Field(alias="PROPHEX_PERSONA_CACHE_MAX")
    max_stream_clients: int = 64
    paths: GatewayPaths

    @field_validator("token", mode="before")
    @classmethod
    def _resolve_token(cls, v: object, info: ValidationInfo) -> object:
        if v and isinstance(v, str) and len(v) >= 12:
            # env 令牌路径不读也不写 `.token`：`.token` 只是无 env 启动的本地种子。
            return v
        env = info.data.get("environment", "development")
        if env == "production":
            raise ValueError("PROPHEX_LOCAL_TOKEN must be set in production (length >= 12)")
        # 明文 token 不进 stderr：桌面宿主会把子进程 stderr 重定向到
        # gateway-stdout.log，落盘即泄露。令牌写入 state_dir/.token（属主读写），stderr 仅提示文件路径。
        state_dir = Path(os.getenv("PROPHEX_STATE_DIR", Path.cwd() / ".runtime" / "local-state"))
        token_file = state_dir / ".token"
        try:
            persisted_token = token_file.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            persisted_token = ""
        except PermissionError as exc:
            # 异常 ACL 阻断读取时先恢复属主 modify 权限再单次重读，避免误当成无令牌覆盖重写。
            if ensure_owner_can_replace(token_file):
                try:
                    persisted_token = token_file.read_text(encoding="utf-8").strip()
                except OSError as retry_exc:
                    logger.warning("Failed to read local token file %s: %s", token_file, retry_exc)
                    persisted_token = ""
            else:
                logger.warning("Failed to read local token file %s: %s", token_file, exc)
                persisted_token = ""
        except OSError as exc:
            logger.warning("Failed to read local token file %s: %s", token_file, exc)
            persisted_token = ""
        if len(persisted_token) >= 12:
            return persisted_token

        token = secrets.token_hex(16)
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            # 原子写：先写同目录临时文件再 os.replace，避免半写状态把空/截断 token 落盘
            # （与 discovery.json 的 _write_discovery_record 风格一致）。
            fd, tmp_path = tempfile.mkstemp(dir=state_dir, prefix=".tmp-", suffix=".token")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(token)
                try:
                    os.replace(tmp_path, token_file)
                except PermissionError:
                    if not ensure_owner_can_replace(token_file):
                        raise
                    os.replace(tmp_path, token_file)
            except OSError:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    logger.debug("Failed to clean up tmp file: %s", tmp_path)
                raise
            # 收成本账户读写（Unix 0600；Windows 走 icacls，授权是 modify 而不是只读——
            # 这一份是会被重写的，只读会让下一轮写不进去）。
            restrict_to_owner(token_file)
            print(f"[Prophex] Generated local token written to: {token_file}", file=sys.stderr)
        except OSError as exc:
            print(
                f"[Prophex] Warning: failed to write token file {token_file}: {exc}",
                file=sys.stderr,
            )
        return token

    @field_validator("default_deepseek_api_key", mode="before")
    @classmethod
    def _resolve_deepseek_api_key(cls, v: object) -> object:
        if v:
            return v
        return os.getenv("DEEPSEEK_API_KEY") or None

    @field_validator("web_allowed_origins", mode="before")
    @classmethod
    def _parse_web_origins(cls, v: object) -> object:
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    @model_validator(mode="after")
    def _validate_token_strength(self) -> "AppSettings":
        if self.environment == "production" and len(self.token) < 24:
            raise ValueError("PROPHEX_LOCAL_TOKEN must be at least 24 characters in production")
        return self

    @classmethod
    def load(cls) -> "AppSettings":
        state_dir = default_state_dir()
        environment = os.getenv("PROPHEX_ENV", "development")
        # 生产环境未设置 PROPHEX_WEB_ALLOWED_ORIGINS 时默认空字符串
        # （解析为空列表，CORS 中间件不注册），强制显式配置——回退到开发源
        # （localhost:5173）等于让生产 CORS 对着开发端口开。
        default_origins = (
            "" if environment == "production" else "http://127.0.0.1:5174,http://localhost:5174"
        )
        if environment == "production" and not os.getenv("PROPHEX_WEB_ALLOWED_ORIGINS"):
            logger.warning(
                "PROPHEX_WEB_ALLOWED_ORIGINS not set in production — CORS will be disabled. Set it explicitly to allow web clients."
            )
        web_dist_value = os.getenv("PROPHEX_WEB_DIST")
        return cls.model_validate(
            {
                "host": os.getenv("PROPHEX_HOST", "127.0.0.1"),
                "port": _env_int("PROPHEX_PORT", 18432),
                "version": os.getenv("PROPHEX_VERSION", "0.4.0"),
                "app_name": os.getenv("PROPHEX_APP_NAME", "Prophex Gateway"),
                "environment": environment,
                "token": os.getenv("PROPHEX_LOCAL_TOKEN"),
                "web_allowed_origins": os.getenv("PROPHEX_WEB_ALLOWED_ORIGINS", default_origins),
                "serve_web": _env_bool("PROPHEX_SERVE_WEB", False),
                "web_dist_dir": Path(web_dist_value) if web_dist_value else None,
                "desktop_host": _env_bool("PROPHEX_DESKTOP_HOST", False),
                "web_log_level": _normalize_web_log_level(
                    os.getenv("PROPHEX_WEB_LOG_LEVEL", "info")
                ),
                "default_deepseek_api_key": os.getenv("PROPHEX_DEEPSEEK_API_KEY"),
                "stop_wait_seconds": resolve_stop_wait_seconds(),
                "max_gateway_port_candidates": _env_int("PROPHEX_MAX_GATEWAY_PORT_CANDIDATES", 10),
                "trust_forwarded_for": _env_bool("PROPHEX_TRUST_FORWARDED_FOR", False),
                "binance_base_url": os.getenv(
                    "PROPHEX_BINANCE_BASE_URL", "https://fapi.binance.com"
                ),
                "binance_spot_base_url": os.getenv(
                    "PROPHEX_BINANCE_SPOT_BASE_URL", "https://data-api.binance.vision"
                ),
                "binance_archive_base_url": os.getenv(
                    "PROPHEX_BINANCE_ARCHIVE_BASE_URL", "https://data.binance.vision"
                ),
                "binance_stream_url": os.getenv(
                    "PROPHEX_BINANCE_STREAM_URL", "wss://fstream.binance.com/market"
                ),
                "binance_request_weight_budget_per_minute": max(
                    100,
                    min(_env_int("PROPHEX_BINANCE_REQUEST_WEIGHT_BUDGET_PER_MINUTE", 1200), 2400),
                ),
                "candle_cache_max_pages_per_request": max(
                    1,
                    min(_env_int("PROPHEX_CANDLE_CACHE_MAX_PAGES", 2), 10),
                ),
                "candle_auto_fill_limit": max(
                    1000, _env_int("PROPHEX_CANDLE_AUTO_FILL_LIMIT", 10000)
                ),
                "provider_request_timeout_seconds": _env_int(
                    "PROPHEX_PROVIDER_TIMEOUT", DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS
                ),
                "log_max_bytes": _env_int("PROPHEX_LOG_MAX_BYTES", 2 * 1024 * 1024),
                "log_max_backup_count": _env_int("PROPHEX_LOG_BACKUP_COUNT", 2),
                "persona_executor_max_workers": max(
                    1, min(_env_int("PROPHEX_PERSONA_MAX_WORKERS", 8), 64)
                ),
                "persona_max_queue_size": max(1, _env_int("PROPHEX_PERSONA_MAX_QUEUE_SIZE", 16)),
                "persona_cache_ttl_seconds": _env_float("PROPHEX_PERSONA_CACHE_TTL", 0.0),
                "persona_cache_max_entries": _env_int("PROPHEX_PERSONA_CACHE_MAX", 1000),
                "paths": GatewayPaths(
                    state_dir=state_dir,
                    discovery_file=state_dir / "discovery.json",
                    database_file=default_database_file(),
                    market_data_dir=Path(
                        os.getenv("PROPHEX_MARKET_DATA_DIR", str(state_dir / "market-data"))
                    ),
                    macro_database_file=state_dir / "macro-data.db",
                    research_context_dir=state_dir / "research-context",
                    log_file=state_dir / "gateway.log",
                    diagnostics_export_dir=state_dir / "exports" / "diagnostics",
                ),
            }
        )
