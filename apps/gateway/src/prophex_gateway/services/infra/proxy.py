from __future__ import annotations

import fnmatch
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field, replace

import httpx

from prophex_gateway.services.infra.loopback import LOOPBACK_HOSTS

ProxySource = str
_SUPPORTED_PROXY_SCHEMES = frozenset({"http", "https"})


@dataclass(frozen=True)
class ProxyPlan:
    """一次代理解析的结果。

    `url` 可能含 `user:pass@`，只给 httpx/websockets 用；日志、诊断和 API 一律用 `display`。
    `egress_fingerprint` 只保留出口 host:port（或 direct），用于判断“用户重连时出口有没有变”。
    """

    source: ProxySource
    url: str | None = field(default=None, repr=False)
    display: str | None = None
    egress_fingerprint: str = "direct"
    generation: int = 0
    unsupported_scheme: str | None = None

    @property
    def is_direct(self) -> bool:
        return self.url is None


def _with_scheme(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        return normalized
    if "://" not in normalized:
        return f"http://{normalized}"
    return normalized


def redact_proxy_url(value: str | None) -> str | None:
    """只保留 scheme://host:port；凭据、路径、查询一律不进入展示面。"""
    if not value:
        return None
    try:
        parsed = urllib.parse.urlsplit(_with_scheme(value))
    except ValueError:
        return None
    if not parsed.hostname:
        return None
    port = f":{parsed.port}" if parsed.port is not None else ""
    return f"{parsed.scheme or 'http'}://{parsed.hostname}{port}"


def proxy_egress_fingerprint(value: str | None) -> str:
    """出口指纹：不含凭据；改密码不算换出口，改 host/port 才算。"""
    if not value:
        return "direct"
    try:
        parsed = urllib.parse.urlsplit(_with_scheme(value))
    except ValueError:
        return "direct"
    if not parsed.hostname:
        return "direct"
    port = f":{parsed.port}" if parsed.port is not None else ""
    return f"{parsed.hostname}{port}"


def _proxy_from_getproxies(proxies: dict[str, str]) -> str | None:
    for key in ("https", "http", "all", "HTTPS", "HTTP", "ALL"):
        value = proxies.get(key)
        if isinstance(value, str) and value.strip():
            return _with_scheme(value)
    return None


def _extract_scheme(url: str | None) -> str | None:
    if not url:
        return None
    try:
        scheme = urllib.parse.urlsplit(_with_scheme(url)).scheme.lower()
    except ValueError:
        return None
    return scheme or None


def _matches_no_proxy(hostname: str, port: int | None, raw_no_proxy: str) -> bool:
    host = hostname.strip("[]").lower()
    if host in LOOPBACK_HOSTS:
        return True
    host_port = f"{host}:{port}" if port is not None else host
    for token in raw_no_proxy.replace(";", ",").split(","):
        pattern = token.strip().lower()
        if not pattern:
            continue
        if pattern == "*":
            return True
        if pattern == "<local>" and "." not in host:
            return True
        target = host_port if ":" in pattern else host
        if "*" in pattern or "?" in pattern:
            if fnmatch.fnmatchcase(target, pattern):
                return True
            continue
        normalized = pattern.lstrip(".")
        if target == normalized or host.endswith(f".{normalized}"):
            return True
    return False


class ProxyResolver:
    """系统代理解析：环境变量优先，其次 Windows/平台系统代理（`getproxies()` 一并读）。"""

    def __init__(self, getproxies: Callable[[], dict[str, str]] | None = None) -> None:
        self._getproxies = getproxies or urllib.request.getproxies

    def _raw_proxies(self) -> dict[str, str]:
        try:
            return dict(self._getproxies())
        except OSError:
            return {}

    def _plan_from_proxies(self, proxies: dict[str, str]) -> ProxyPlan:
        url = _proxy_from_getproxies(proxies)
        scheme = _extract_scheme(url)
        if scheme is not None and scheme not in _SUPPORTED_PROXY_SCHEMES:
            return ProxyPlan(
                source="system",
                url=None,
                display=redact_proxy_url(url) or "direct",
                egress_fingerprint="direct",
                unsupported_scheme=scheme,
            )
        return ProxyPlan(
            source="system",
            url=url,
            display=redact_proxy_url(url) or "direct",
            egress_fingerprint=proxy_egress_fingerprint(url),
        )

    def resolve(self) -> ProxyPlan:
        return self._plan_from_proxies(self._raw_proxies())

    def resolve_with_raw(self) -> tuple[ProxyPlan, dict[str, str]]:
        proxies = self._raw_proxies()
        return self._plan_from_proxies(proxies), proxies

    def resolve_for(
        self,
        target_url: str | None,
        *,
        base_plan: ProxyPlan | None = None,
        raw_proxies: dict[str, str] | None = None,
    ) -> ProxyPlan:
        """按目标 URL 解析代理计划：自动对回环地址与 `NO_PROXY` / `ProxyOverride` 名单直连绕行。"""
        if base_plan is None or raw_proxies is None:
            proxies = self._raw_proxies()
            base = self._plan_from_proxies(proxies)
        else:
            proxies = raw_proxies
            base = base_plan
        if base.url is None or not target_url:
            return base
        try:
            parsed = urllib.parse.urlsplit(target_url)
        except ValueError:
            return base
        if not parsed.hostname:
            return base
        no_proxy = proxies.get("no") or proxies.get("NO") or ""
        if _matches_no_proxy(parsed.hostname, parsed.port, no_proxy):
            return ProxyPlan(
                source="bypass", url=None, display="direct", egress_fingerprint="direct"
            )
        return base


class ProxyRuntime:
    """当前生效的代理计划。

    系统代理是用户随时会改的外部事实，对它的**每次观察都当场重读**——解析是一次
    微秒级的注册表/环境读，流线程每 0.2 秒观察一次也毫无成本；任何 stale 缓存都会
    制造两类事故：消费方拿到的计划落后于系统真相，以及"出口变了"要等别人恰好
    轮询过才被看见。计划变了就换一代；`httpx.Client` 在构造时冻结代理
    （`trust_env=False` + 显式 `proxy=`），所以换代必须重建 client——
    `HttpClientPool` 按代际自动完成。`POST /network/reconnect` 调 `refresh()`：
    重读之外再无条件换代，显式重连要的是"马上重建"，哪怕出口没变。
    """

    def __init__(self, resolver: ProxyResolver | None = None) -> None:
        self._resolver = resolver or ProxyResolver()
        self._lock = threading.Lock()
        self._generation = 1
        self._plan = replace(self._resolver.resolve(), generation=self._generation)

    @property
    def generation(self) -> int:
        return self.current().generation

    def current(self) -> ProxyPlan:
        with self._lock:
            plan = self._resolver.resolve()
            changed = (
                plan.egress_fingerprint != self._plan.egress_fingerprint
                or plan.url != self._plan.url
            )
            if changed:
                self._generation += 1
            self._plan = replace(plan, generation=self._generation)
            return self._plan

    def refresh(self) -> ProxyPlan:
        """重读系统代理并无条件换代；显式重连专用。"""
        with self._lock:
            self._generation += 1
            plan = self._resolver.resolve()
            self._plan = replace(plan, generation=self._generation)
            return self._plan

    def current_for(self, target_url: str | None) -> ProxyPlan:
        with self._lock:
            plan, raw_proxies = self._resolver.resolve_with_raw()
            changed = (
                plan.egress_fingerprint != self._plan.egress_fingerprint
                or plan.url != self._plan.url
            )
            if changed:
                self._generation += 1
            self._plan = replace(plan, generation=self._generation)
            current_plan = self._plan
            generation = self._generation
        if not target_url:
            return current_plan
        resolved = self._resolver.resolve_for(target_url, base_plan=plan, raw_proxies=raw_proxies)
        return replace(resolved, generation=generation)

    def build_client(
        self,
        *,
        timeout: httpx.Timeout | None = None,
        target_url: str | None = None,
    ) -> httpx.Client:
        """按**当前计划**新建 client；重连必须调这里，不能复用旧 client。

        `trust_env=False` + 显式 `proxy=`：httpx 在构造时冻结代理，且系统代理变化
        不会被已存在的 client 感知。传 `target_url` 时额外对回环与 `NO_PROXY` 目标直连绕行。
        """
        client_timeout = timeout or httpx.Timeout(30.0)
        plan = self.current_for(target_url)
        if plan.url is None:
            return httpx.Client(timeout=client_timeout, trust_env=False)
        return httpx.Client(timeout=client_timeout, trust_env=False, proxy=plan.url)

    def websocket_proxy(self, target_url: str | None = None) -> str | None:
        """websockets 的 proxy 参数：按目标 URL 解析 `NO_PROXY` 与回环绕行，计划直连时返回 `None`。"""
        return self.current_for(target_url).url


def redact_proxy_credentials(value: str) -> str:
    """把异常/日志里可能出现的代理 URL 凭据抹掉，只保留 scheme://host:port。"""
    # httpx/websockets 的异常通常把 URL 放在 "proxy=..." 或裸 URL 里；按 token 粗略替换。
    parts = value.split()
    redacted: list[str] = []
    for part in parts:
        candidate = part.strip("'\"()[],;")
        if "://" in candidate and "@" in candidate:
            prefix = candidate[: candidate.index("://") + 3]
            redacted.append(
                part.replace(candidate, redact_proxy_url(candidate) or f"{prefix}[redacted]")
            )
        else:
            redacted.append(part)
    return " ".join(redacted)
